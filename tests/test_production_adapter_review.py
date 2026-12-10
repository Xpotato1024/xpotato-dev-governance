"""Independent regressions for the public production host/CLI boundary."""
import importlib.util
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

from devgov.core import canonical
from devgov.production import ProductionStore
from devgov.production_host import ProductionExecutor
from devgov.models import profile_digest
from devgov.scheduling import build_schedule
from devgov.forecast import assess_commitment, forecast_completion


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("production_review_journey", ROOT / "scripts/production_journey.py")
JOURNEY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(JOURNEY)


MODEL_CONTEXT_CHECK = """import json, sys
request = json.load(sys.stdin)
contexts = []
for message in request['messages']:
    for line in message['content'].splitlines():
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict) and 'operation' in value and 'acceptance_criteria' in value:
            contexts.append(value)
assert len(contexts) == 1, 'production task context missing or ambiguous'
context = contexts[0]
assert context['program_id'] == 'fixture'
assert context['operation']['id'] == 'A'
assert context['operation']['task_family'] == 'small-change'
assert context['operation']['requirement_ids'] == ['AC-PROJECT']
assert context['order']['id'] == 'order'
assert context['order']['target_id'] == 'product'
assert context['order']['required_ids'] == ['AC-PROJECT']
assert [(item['id'], item['statement']) for item in context['acceptance_criteria']] == [
    ('AC-PROJECT', 'Calculation is accepted')]
print('reviewable fixture artifact')
"""


def model_fixture(base, *, family="small-change", broader_scope=False, actor_capacity=1):
    registry, control, database, problem, authority = JOURNEY.prepare(base)
    clock = datetime.now(timezone.utc)
    now, later = clock.isoformat(), (clock + timedelta(minutes=5)).isoformat()
    model = {"id": "model", "model_id": "local-fixture", "model_version": "fixture-1",
             "harness_version": "fixture-1", "reasoning_effort": "low", "execution_channel": "cli",
             "actor": "worker", "roles": ["worker"], "task_classes": ["T2"], "capabilities": ["code"],
             "context_tokens": 65536, "data_policies": ["private"], "max_output_tokens": 1024,
             "max_concurrency": 1, "timeout_s": 5, "cost_per_call": 0,
             "transport": {"type": "command", "argv": [sys.executable, "-c", MODEL_CONTEXT_CHECK]}}
    payload = {"kind": "model_evaluation", "id": "qualified-small-change", "target_id": "product",
               "revision": problem["orders"][0]["revision"], "snapshot": registry.snapshot,
               "task_class": "T2", "task_family": "small-change", "evaluation_suite_version": "v1",
               "profile_digest": profile_digest(model), "runner_actor": "worker", "evaluator_actor": "reviewer",
               "sample_count": 5, "issued_at": now, "expires_at": later, "evidence_ref": "independent-fixture",
               "metrics": {"cost_unit": "USD", "independent_acceptance_rate": 1,
                           "contract_violation_rate": 0, "tool_failure_rate": 0,
                           "cost_per_accepted_task": 0, "p95_end_to_end_s": 1}}
    paths = ["calculation.py", "governance/project.json"] if broader_scope else ["calculation.py"]
    routing = {"schema_version": 1, "phases": {"implement": {
        "execution_kind": "model", "paths": paths, "record_ids": ["REQ-PROJECT"], "timeout_s": 5,
        "max_output_tokens": 512, "risk_profile": "standard", "stage": "local",
        "model_request": {"task_class": "T2", "task_family": "small-change", "evaluation_suite_version": "v1",
                          "required_capabilities": ["code"], "data_policy": "private", "min_samples": 2,
                          "max_cost": 1, "max_latency_s": 5}}}, "profiles": [model],
        "evaluations": [authority.sign("reviewer", payload, now=now, ttl_s=300)],
        "availability": [{"profile_id": "model", "profile_digest": profile_digest(model), "available": True,
                          "observed_at": now, "expires_at": later, "active_count": 0}]}
    routing_path = control / "routing.json"
    routing_path.write_bytes(canonical(routing))
    config_path = control / "config.json"
    config = json.loads(config_path.read_text())
    config["profiles"]["model"] = {"kind": "model", "actor": "worker", "minimum_demands": {"worker": 1},
        "writes": False, "paths": ["calculation.py"], "record_ids": ["REQ-PROJECT"], "timeout_s": 5,
        "routing_path": str(routing_path)}
    config_path.write_bytes(canonical(config))
    policy_path = control / "policy.json"
    policy = json.loads(policy_path.read_text())
    for grant in policy["grants"]:
        if grant["actor"] == "worker":
            grant["paths"] = ["calculation.py"]
    policy_path.write_bytes(canonical(policy))
    op = problem["operations"][0]
    op.update(phase="implement", task_family=family, produces=["artifact_ready"])
    op["modes"][0].update(kind="model", profile_id="model", qualification_ref="qualified-small-change")
    problem["operations"] = [op]
    next(resource for resource in problem["resources"] if resource["id"] == "worker")["capacity"] = actor_capacity
    with ProductionStore(database) as store:
        store.import_problem(problem)
        store.commit_plan("fixture", build_schedule(store.snapshot("fixture")), expected_version=store.version("fixture"))
    return ProductionExecutor(registry, database, config_path, policy_path, authority.root), database


class ProductionAdapterReviewTests(unittest.TestCase):
    def test_cli_and_mcp_forecast_retain_the_supplied_plan(self):
        from devgov.mcp import Server
        problem = json.loads((ROOT / "examples/production-plan.json").read_text())
        data = json.loads((ROOT / "examples/production-forecast-data.json").read_text())
        plan = build_schedule(problem, method="cp-sat", max_seconds=0.3)
        with tempfile.TemporaryDirectory() as temporary:
            plan_path = Path(temporary) / "plan.json"
            plan_path.write_bytes(canonical(plan))
            result = subprocess.run([sys.executable, "-m", "devgov", "--root", str(ROOT),
                "production", "forecast", "--input", str(ROOT / "examples/production-plan.json"),
                "--data", str(ROOT / "examples/production-forecast-data.json"), "--plan", str(plan_path),
                "--simulations", "4"], cwd=ROOT, capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            for report in [json.loads(result.stdout), Server(ROOT).call("xdg_production_forecast", {
                    "problem": problem, "data": data, "plan": plan, "simulations": 4})]:
                self.assertEqual(report["baseline_plan_id"], plan["id"])
                self.assertEqual(report["baseline_plan"], plan)
                self.assertFalse(report["commitment_authorized"])

    def test_cli_recovery_requires_the_observed_fence(self):
        with tempfile.TemporaryDirectory() as temporary:
            registry, control, database, problem, _ = JOURNEY.prepare(Path(temporary))
            now = problem["now"]
            with ProductionStore(database) as store:
                store.import_problem(problem)
                store.commit_plan("fixture", build_schedule(store.snapshot("fixture")),
                                  expected_version=store.version("fixture"))
                claim = store.claim("fixture", "A", "worker", now=now, lease_s=30,
                                    request_id="generation-fixture", authorize=lambda *args: {"allowed": True})
                store.mark_dispatched(claim["attempt_id"], fence=claim["fence"], now=now)
                recovered = store.recover_execution(claim["attempt_id"], fence=claim["fence"], now=now,
                    observation={"state": "not_executed", "definitive": True, "prevents_late_execution": True},
                    authorize=lambda *args: {"allowed": True})
                self.assertGreater(recovered["fence"], claim["fence"])
            observation = control / "recovery.json"
            observation.write_bytes(canonical({"state": "not_found"}))
            argv = [sys.executable, "-m", "devgov", "--root", str(registry.root), "production", "recover",
                    "--program", "fixture", "--database", str(database), "--attempt", claim["attempt_id"],
                    "--now", str(now), "--input", str(observation)]
            for fence_args in [[], ["--fence", str(claim["fence"])]]:
                result = subprocess.run(argv + fence_args, cwd=ROOT, capture_output=True, text=True, timeout=10)
                self.assertNotEqual(result.returncode, 0, result.stdout)
            result = subprocess.run(argv + ["--fence", str(recovered["fence"])], cwd=ROOT,
                                    capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["action"], "quarantine")
            with ProductionStore(database) as store:
                self.assertTrue(store.snapshot("fixture")["reservations"])

    def test_cli_commitment_cannot_authorize_another_orders_target(self):
        with tempfile.TemporaryDirectory() as temporary:
            registry, control, database, problem, authority = JOURNEY.prepare(Path(temporary))
            first = deepcopy(problem["orders"][0])
            first["acceptance_operation_id"] = "release-a"
            second = deepcopy(first)
            second.update(id="other-order", target_id="other-product", acceptance_operation_id="release-b")
            operations = []
            for suffix, owner in (("a", first["id"]), ("b", second["id"])):
                work = deepcopy(problem["operations"][0])
                work.update(id="work-" + suffix, order_id=owner, task_family="verify")
                release = deepcopy(problem["operations"][2])
                release.update(id="release-" + suffix, order_id=owner, phase="release", task_family="release",
                               depends_on=[{"operation_id": work["id"], "event": "check_pass"}])
                release["modes"][0].update(actor="release", profile_id="release")
                operations.extend((work, release))
            problem.update(orders=[first, second], operations=operations)
            problem["policy"]["wip_limit"] = 2
            data = {"schema_version": 1, "model_version": "test-forecaster", "data_version": "test-records",
                    "scope_class": "test-two-deliveries", "calibration_records": []}
            for index in range(30):
                issued = problem["now"] - 1000 + index * 10
                data["calibration_records"].append({
                    "id": "forecast-" + str(index), "outcome_id": "outcome-" + str(index),
                    "issued_at": issued, "observed_at": issued + 4, "actual_completion_at": issued + 2,
                    "training_cutoff_at": issued - 1, "training_observation_ids": [],
                    "model_version": "test-forecaster", "data_version": "test-records",
                    "scope_class": "test-two-deliveries", "method": "sgs", "policy_snapshot": registry.snapshot,
                    "task_families": ["release", "verify"], "profile_ids": ["check", "release"],
                    "forecast_source_sha256": first["source_sha256"], "outcome_source_sha256": first["source_sha256"],
                    "forecast_scope_version": "past-scope", "outcome_scope_version": "past-scope",
                    "quantiles": {"0.9": issued + 10}, "evidence_ref": "held-out-test-outcome"})
            with ProductionStore(database) as store:
                store.import_problem(problem)
                basis = store.snapshot("fixture")
                plan = build_schedule(basis)
                forecast = forecast_completion(basis, data, simulations=40)
                self.assertTrue(assess_commitment(basis, plan, forecast, "other-order", problem["now"] + 30,
                                                 min_probability=0.9)["supported"])
                store.commit_plan("fixture", plan, expected_version=store.version("fixture"))
                store.record_forecast("fixture", forecast)
            commitment = {"id": "wrong-target-commitment", "order_id": "other-order", "plan_id": plan["id"],
                          "forecast_id": forecast["id"], "due_at": problem["now"] + 30,
                          "authorizer": "owner", "risk_rule": "explicit-test-rule", "min_probability": 0.9,
                          "scope_version": second["scope_version"], "source_sha256": second["source_sha256"],
                          "revision": second["revision"], "policy_snapshot": problem["policy_snapshot"]}
            proof = {"commitment": commitment, "request": {"actor": "owner", "profile": "standard", "stage": "local",
                     "paths": ["calculation.py"], "record_ids": ["REQ-PROJECT"], "implementers": ["worker"]}}
            proof_path = control / "commitment.json"
            proof_path.write_bytes(canonical(proof))
            # Owner is granted commit_delivery for product, not other-product.
            result = subprocess.run([sys.executable, "-m", "devgov", "--root", str(registry.root),
                "production", "commitment", "--program", "fixture", "--order", "order", "--database", str(database),
                "--input", str(proof_path), "--trust-dir", str(authority.root), "--policy", str(control / "policy.json")],
                cwd=ROOT, capture_output=True, text=True, timeout=10)
            self.assertNotEqual(result.returncode, 0, "CLI target grant authorized a different commitment order: " + result.stdout)
            self.assertIn("commitment order differs", result.stderr)
            with ProductionStore(database) as store:
                self.assertFalse(store.commitments("fixture"))

    def test_qualified_model_executes_actual_selected_artifact_without_acceptance(self):
        with tempfile.TemporaryDirectory() as temporary:
            executor, database = model_fixture(Path(temporary))
            result = executor.run_operation("fixture", "A")
            self.assertTrue(result["executed"], result)
            self.assertEqual(result["result"]["status"], "pass", result)
            artifact = json.loads((Path(result["result"]["output_dir"]) / "model-output.json").read_text())
            self.assertEqual(artifact["actual_profile_id"], "model")
            self.assertEqual(artifact["text"], "reviewable fixture artifact")
            self.assertFalse(artifact["independent_acceptance"])
            with ProductionStore(database) as store:
                snapshot = store.snapshot("fixture")
                self.assertEqual(snapshot["operations"][0]["state"], "done")
                self.assertEqual(snapshot["operations"][0]["events"]["artifact_ready"]["source_sha256"],
                                 snapshot["orders"][0]["source_sha256"])
                self.assertIsNone(snapshot["orders"][0]["accepted_at"])
                self.assertEqual(len(store.attempts("fixture")), 1)
                self.assertEqual(store.attempts("fixture")[0]["status"], "finished")

    def test_actual_model_dispatch_rejects_different_task_family_qualification(self):
        with tempfile.TemporaryDirectory() as temporary:
            executor, database = model_fixture(Path(temporary), family="security-audit")
            result = executor.run_operation("fixture", "A")
            self.assertFalse(result["executed"], "qualification for a different operation family executed")
            with ProductionStore(database) as store:
                self.assertFalse(store.attempts("fixture"))

    def test_actual_model_scope_cannot_exceed_authorized_profile_scope(self):
        with tempfile.TemporaryDirectory() as temporary:
            executor, database = model_fixture(Path(temporary), broader_scope=True)
            result = executor.run_operation("fixture", "A")
            self.assertFalse(result["executed"], "model received source outside the policy-authorized profile scope")
            with ProductionStore(database) as store:
                self.assertFalse(store.attempts("fixture"))

    def test_actual_profile_concurrency_bounds_reserved_actor_capacity(self):
        with tempfile.TemporaryDirectory() as temporary:
            executor, database = model_fixture(Path(temporary), actor_capacity=2)
            result = executor.run_operation("fixture", "A")
            self.assertFalse(result["executed"], "reserved actor capacity exceeds selected profile max_concurrency")
            with ProductionStore(database) as store:
                self.assertFalse(store.attempts("fixture"))

    def test_cli_cannot_accept_old_signed_source_after_checkout_changes(self):
        with tempfile.TemporaryDirectory() as temporary:
            registry, control, database, problem, authority = JOURNEY.prepare(Path(temporary))
            with ProductionStore(database) as store:
                store.import_problem(problem)
            executor = ProductionExecutor(registry, database, control / "config.json", control / "policy.json", authority.root)
            for _ in range(5):
                executor.run("fixture", max_seconds=3, max_operations=3, max_parallel=2)
                with ProductionStore(database) as store:
                    current = store.snapshot("fixture")
                if all(op["state"] == "done" for op in current["operations"]):
                    break
            self.assertTrue(all(op["state"] == "done" for op in current["operations"]))
            order = current["orders"][0]
            payload = {"project_id": registry.project["id"], "target_id": order["target_id"],
                       "revision": order["revision"], "snapshot": current["policy_snapshot"],
                       "source_sha256": order["source_sha256"], "scope_version": order["scope_version"],
                       "kind": "completion", "id": "order", "production_event": "order_acceptance"}
            proof = {"envelope": authority.sign("release", payload),
                     "evidence": {"source_sha256": order["source_sha256"], "observed_at": int(time.time()),
                                  "evidence_ref": "prior-source-acceptance"},
                     "request": {"actor": "release", "profile": "standard", "stage": "local",
                                 "paths": ["calculation.py"], "record_ids": ["REQ-PROJECT"]}}
            proof_path = control / "acceptance.json"
            proof_path.write_bytes(canonical(proof))
            # Real source change after independently checked evidence was issued.
            (registry.root / "calculation.py").write_text("def add(a, b):\n    return 0\n")
            result = subprocess.run([sys.executable, "-m", "devgov", "--root", str(registry.root),
                "production", "accept-order", "--program", "fixture", "--order", "order",
                "--database", str(database), "--input", str(proof_path), "--trust-dir", str(authority.root),
                "--policy", str(control / "policy.json")], cwd=ROOT, capture_output=True, text=True, timeout=10)
            self.assertNotEqual(result.returncode, 0,
                                "stale receipt accepted the changed checkout: " + result.stdout)
            with ProductionStore(database) as store:
                self.assertIsNone(store.snapshot("fixture")["orders"][0]["accepted_at"])


if __name__ == "__main__":
    unittest.main()
