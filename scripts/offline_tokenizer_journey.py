"""Installed-wheel cold-cache acceptance using the real tokenizer and host path."""
from contextlib import redirect_stdout
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import subprocess
import sys


BASE = Path(sys.argv[1]).resolve()
BASE.mkdir(parents=True)
CACHE = BASE / "empty-tokenizer-cache"
CACHE.mkdir()
os.environ["TIKTOKEN_CACHE_DIR"] = str(CACHE)
os.environ["DATA_GYM_CACHE_DIR"] = str(CACHE)
NETWORK_ATTEMPTS = []


def deny_network(event, args):
    if event in {"socket.connect", "socket.connect_ex", "socket.getaddrinfo"}:
        NETWORK_ATTEMPTS.append(event)
        raise PermissionError("offline tokenizer acceptance forbids network access")


# This blocks real DNS/socket calls. No tokenizer, vocabulary, downloader,
# resolver, signature, or model qualification logic is replaced by a stub.
sys.addaudithook(deny_network)

import devgov
from devgov.context import token_counter
from devgov.core import Registry, canonical, main
from devgov.execution import QualifiedProfileResolver
from devgov.host import LocalHost
from devgov.models import profile_digest
from devgov.policy import EvidenceAuthority, PolicyEngine
from devgov.project import initialize_project

assert Path(devgov.__file__).resolve().is_relative_to(Path(sys.prefix).resolve()), devgov.__file__
PROJECT = BASE / "project"
initialize_project(PROJECT, "offline-tokenizer", "Implement the sample feature",
                   "The sample feature works and is independently accepted", [sys.executable, "-c", "pass"])
(PROJECT / "src").mkdir()
(PROJECT / "src/app.py").write_text("implemented = False\n")
for arguments in (["git", "init", "-q"], ["git", "add", "."],
                  ["git", "-c", "user.name=XDG acceptance", "-c", "user.email=fixture@localhost", "commit", "-qm", "offline fixture"]):
    subprocess.run(arguments, cwd=PROJECT, check=True, capture_output=True)
revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=PROJECT, text=True).strip()
registry = Registry(PROJECT)
task = {"schema_version": 1, "id": "offline-packet", "goal": "日本語の仕様を検証する",
        "revision": revision, "base_revision": revision, "snapshot": registry.snapshot,
        "target_id": "product", "actor": "worker", "role": "worker", "risk_profile": "standard",
        "paths": ["src/app.py"], "requirement_ids": ["REQ-PROJECT"],
        "check_ids": list(registry.project["checks"]), "authorization_ref": "offline-fixture-delegation"}
task_path = BASE / "task.json"
task_path.write_bytes(canonical(task))
output = io.BytesIO()
stream = io.TextIOWrapper(output, encoding="utf-8")
with redirect_stdout(stream):
    code = main(["--root", str(PROJECT), "packet", "--task", str(task_path), "--max-tokens", "16000"])
stream.flush()
assert code == 0
packet = json.loads(output.getvalue())
assert packet["tokenizer"]["data_source"] == "bundled" and packet["token_count"] > 0
assert packet["permission_granted"] is False
clock = datetime.now(timezone.utc)
now, later = clock.isoformat(), (clock + timedelta(minutes=30)).isoformat()
authority = EvidenceAuthority.create(BASE / "trust", "offline-tokenizer", {
    "worker": {"roles": ["worker"], "targets": ["product"]},
    "evaluator": {"roles": ["independent_reviewer"], "targets": ["product"]},
}, candidate_root=PROJECT)
profile = {"id": "offline-command", "model_id": "command-fixture", "model_version": "1",
           "harness_version": "1", "reasoning_effort": "low", "execution_channel": "cli",
           "roles": ["worker"], "task_classes": ["T2"], "capabilities": ["code"],
           "context_tokens": 65536, "actor": "worker", "data_policies": ["private"],
           "cost_per_call": 0, "max_output_tokens": 1024, "timeout_s": 5,
           "transport": {"type": "command", "argv": [sys.executable, "-c", "print('fixture')"]}}
evaluation = {"kind": "model_evaluation", "id": "offline-evaluation", "target_id": "product",
              "revision": revision, "snapshot": registry.snapshot, "task_class": "T2",
              "task_family": "feature", "evaluation_suite_version": "v1",
              "profile_digest": profile_digest(profile), "runner_actor": "worker", "evaluator_actor": "evaluator",
              "sample_count": 5, "issued_at": now, "expires_at": later, "evidence_ref": "offline-fixture-results",
              "metrics": {"cost_unit": "USD", "independent_acceptance_rate": 1, "contract_violation_rate": 0,
                          "tool_failure_rate": 0, "cost_per_accepted_task": 0, "p95_end_to_end_s": 1}}
phase = {"execution_kind": "model", "paths": ["src/app.py"], "record_ids": ["REQ-PROJECT"],
         "timeout_s": 10, "max_output_tokens": 512, "risk_profile": "standard", "stage": "local",
         "model_request": {"task_class": "T2", "task_family": "feature", "evaluation_suite_version": "v1",
                           "required_capabilities": ["code"], "data_policy": "private",
                           "max_cost": 3, "max_latency_s": 10, "min_samples": 2}}
config = {"schema_version": 1, "phases": {"implement": phase}, "profiles": [profile],
          "evaluations": [authority.sign("evaluator", evaluation, now=now, ttl_s=1800)],
          "availability": [{"profile_id": profile["id"], "profile_digest": profile_digest(profile),
                            "available": True, "observed_at": now, "expires_at": later, "active_count": 0}]}
policy = {"schema_version": 1, "project_id": "offline-tokenizer", "snapshot": registry.snapshot,
          "grants": [{"actor": "worker", "actions": ["execute"], "targets": ["product"], "paths": ["src/*"],
                      "record_ids": ["REQ-PROJECT"], "stages": ["local"], "profiles": ["standard"]}],
          "profiles": {"standard": {"allow_deferred": []}}, "protected_paths": [],
          "required_gates": {"local": []}, "nonwaivable": [], "debt_budget": {"max_open": 0, "max_risk": 0}}
engine = PolicyEngine(policy, authority)
resolver = QualifiedProfileResolver(registry, config, authority, execution_dir=BASE / "execution")
with LocalHost(registry, BASE / "host.sqlite", authority.verify_receipt,
               authorize_action=engine.evaluate, project_id="offline-tokenizer", profile_resolver=resolver) as host:
    host.initialize("product", revision, ["worker"], now)
    work = host.sync("product", now)["dispatchable"][0]
    selected = resolver.resolve(work, host.observations("product"), now)
    assert selected is not None and selected["execution_kind"] == "qualified_model"
    selected_path = Path(selected["argv"][selected["argv"].index("--selected") + 1])
    bundle = json.loads(selected_path.read_text())
    assert resolver.last_decision["status"] == "selected"
    assert bundle["tokenizer"]["data_source"] == "bundled"
    assert bundle["serialized_input_tokens"] > 0
    expected = bundle["serialized_input_tokens"] + bundle["request"]["max_tokens"] + bundle["framing_reserve_tokens"]
    assert bundle["task"]["context_tokens"] == expected
    assert host.status("product")["program_completion_authorized"] is False
    unavailable = deepcopy(config)
    unavailable["phases"]["implement"]["model_request"]["tokenizer"] = "tiktoken:o200k_base"
    blocked = QualifiedProfileResolver(registry, unavailable, authority, execution_dir=BASE / "blocked-execution")
    assert blocked(work, host.observations("product"), now) is None
    assert blocked.last_decision["status"] == "blocked"
    assert blocked.last_decision["permission_granted"] is False
    assert "TIKTOKEN_CACHE_DIR" in blocked.last_decision["reason"]
# Optional encodings fail cleanly without falling back, mutating caches or
# attempting the formerly implicit first-use download.
try:
    token_counter("tiktoken:o200k_base")
except ValueError as error:
    assert "TIKTOKEN_CACHE_DIR" in str(error) and "does not download" in str(error)
else:
    raise AssertionError("an unprovisioned optional encoding must fail closed")
assert NETWORK_ATTEMPTS == []
assert list(CACHE.iterdir()) == []
print(json.dumps({"status": "pass", "tokenizer": packet["tokenizer"],
                  "packet_cli": "pass", "packet_tokens": packet["token_count"],
                  "qualified_model_preflight": "pass", "model_input_tokens": bundle["serialized_input_tokens"],
                  "model_reserved_tokens": bundle["task"]["context_tokens"],
                  "missing_optional_encoding": "blocked", "network_attempts": NETWORK_ATTEMPTS,
                  "cache_files_created": 0, "program_completion_authorized": False}))
