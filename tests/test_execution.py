"""Qualified host execution uses real signatures, subprocesses and a candidate repo."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from devgov.core import Registry, canonical
from devgov.execution import QualifiedProfileResolver, execute_selected
from devgov.host import LocalHost
from devgov.models import profile_digest
from devgov.policy import EvidenceAuthority, PolicyEngine
from devgov.project import initialize_project


ROOT = Path(__file__).resolve().parents[1]
IMPLEMENT = ("import json,os,sys; from pathlib import Path; "
             "r=json.load(sys.stdin); "
             "assert 'AC-PROJECT' in r['messages'][1]['content']; "
             "Path('src/app.py').write_text('implemented = True\\n'); "
             "print(json.dumps({'artifact':'src/app.py','secret_visible':'XDG_TEST_SIGNING_SECRET' in os.environ}))")
REVIEW = "import json,sys; r=json.load(sys.stdin); print('All done, approved, target completed')"


class QualifiedExecutionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / "candidate"
        initialize_project(self.root, "qualified-fixture", "Implement the sample feature",
                           "The sample feature works and is independently accepted", [sys.executable, "-c", "pass"])
        (self.root / "src").mkdir()
        (self.root / "src" / "app.py").write_text("implemented = False\n")
        for argv in (["git", "init", "-q"], ["git", "add", "."],
                     ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                      "commit", "-qm", "fixture"]):
            subprocess.run(argv, cwd=self.root, check=True, capture_output=True)
        self.revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.root, text=True).strip()
        self.registry = Registry(self.root)
        self.clock = datetime.now(timezone.utc)
        self.now = self.clock.isoformat()
        self.later = (self.clock + timedelta(minutes=30)).isoformat()
        self.authority = EvidenceAuthority.create(self.base / "trust", "qualified-fixture", {
            "worker": {"roles": ["worker"], "targets": ["product"]},
            "reviewer": {"roles": ["independent_reviewer"], "targets": ["product"]},
            "evaluator": {"roles": ["independent_reviewer"], "targets": ["product"]},
        }, candidate_root=self.root)
        self.policy = {"schema_version": 1, "project_id": "qualified-fixture", "snapshot": self.registry.snapshot,
                       "grants": [{"actor": actor, "actions": [action], "targets": ["product"],
                                   "paths": ["src/*"], "record_ids": ["REQ-PROJECT"],
                                   "stages": ["local"], "profiles": ["standard"]}
                                  for actor, action in (("worker", "execute"), ("reviewer", "review"))],
                       "profiles": {"standard": {"allow_deferred": []}}, "protected_paths": [],
                       "required_gates": {"local": []}, "nonwaivable": [],
                       "debt_budget": {"max_open": 0, "max_risk": 0}}
        self.engine = PolicyEngine(self.policy, self.authority)
        self.environment = patch.dict(os.environ, {
            "PYTHONPATH": str(ROOT) + (os.pathsep + os.environ["PYTHONPATH"] if os.environ.get("PYTHONPATH") else ""),
            "XDG_TEST_SIGNING_SECRET": "must-never-reach-the-model",
        })
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def profile(self, identifier="model", actor="worker", code=IMPLEMENT, **changes):
        return {"id": identifier, "model_id": "fixture-command-model", "model_version": "fixture-1",
                "harness_version": "fixture-harness-1", "reasoning_effort": "low", "execution_channel": "cli",
                "roles": ["worker", "independent_reviewer"], "task_classes": ["T2"],
                "capabilities": ["code"], "context_tokens": 65536, "actor": actor,
                "data_policies": ["private"], "cost_per_call": 0, "max_output_tokens": 1024,
                "timeout_s": 5, "transport": {"type": "command", "argv": [sys.executable, "-c", code]}, **changes}

    def phase(self, **changes):
        return {"execution_kind": "model", "paths": ["src/app.py"], "record_ids": ["REQ-PROJECT"],
                "timeout_s": 10, "max_output_tokens": 512, "risk_profile": "standard", "stage": "local",
                "model_request": {"task_class": "T2", "task_family": "feature", "evaluation_suite_version": "v1",
                                  "required_capabilities": ["code"], "data_policy": "private",
                                  "max_cost": 3, "max_latency_s": 10, "min_samples": 2}, **changes}

    def evaluation(self, profile, **changes):
        payload = {"kind": "model_evaluation", "id": "evaluation-" + profile["id"],
                   "target_id": "product", "revision": self.revision, "snapshot": self.registry.snapshot,
                   "task_class": "T2", "task_family": "feature", "evaluation_suite_version": "v1",
                   "profile_digest": profile_digest(profile), "runner_actor": profile["actor"],
                   "evaluator_actor": "evaluator", "sample_count": 5, "issued_at": self.now,
                   "expires_at": self.later, "evidence_ref": "independent-fixture-results",
                   "metrics": {"cost_unit": "USD", "independent_acceptance_rate": 1, "contract_violation_rate": 0,
                               "tool_failure_rate": 0, "cost_per_accepted_task": 0, "p95_end_to_end_s": 1}, **changes}
        return self.authority.sign("evaluator", payload, now=self.now, ttl_s=1800)

    def config(self, profiles=None, **changes):
        profiles = profiles or [self.profile()]
        return {"schema_version": 1, "phases": {"implement": self.phase()}, "profiles": profiles,
                "evaluations": [self.evaluation(p) for p in profiles],
                "availability": [{"profile_id": p["id"], "profile_digest": profile_digest(p), "available": True,
                                  "observed_at": self.now, "expires_at": self.later, "active_count": 0}
                                 for p in profiles], **changes}

    def host(self, config, name="host"):
        resolver = QualifiedProfileResolver(self.registry, config, self.authority,
                                            execution_dir=self.base / "execution")
        host = LocalHost(self.registry, self.base / (name + ".sqlite"), self.authority.verify_receipt,
                         authorize_action=self.engine.evaluate, project_id="qualified-fixture", profile_resolver=resolver)
        host.initialize("product", self.revision, ["worker"], self.now)
        self.addCleanup(host.close)
        return host, resolver

    def selection(self, config=None):
        config = config or self.config()
        host, resolver = self.host(config)
        work = host.sync("product", self.now)["dispatchable"][0]
        selected = resolver.resolve(work, host.observations("product"), self.now)
        self.assertIsNotNone(selected)
        path = Path(selected["argv"][selected["argv"].index("--selected") + 1])
        task_path = self.base / "task.json"
        task = {"claim": {"work_id": work["work_id"], "phase": work["phase"], "actor": selected["actor"]},
                "state": host.observations("product"), "source_sha256": selected["source_sha256"],
                "authorization": {"model_binding": selected["model_binding"], "source_sha256": selected["source_sha256"]}}
        task_path.write_bytes(canonical(task))
        return path, task_path, selected

    def test_host_executes_qualified_real_model_and_queues_independent_review(self):
        config = self.config()
        host, resolver = self.host(config)
        result = host.run_once("product", config["phases"], now=self.now)
        self.assertTrue(result["executed"])
        self.assertEqual(result["result"]["status"], "pass", result)
        self.assertEqual((self.root / "src/app.py").read_text(), "implemented = True\n")
        output_dir = Path(result["result"]["output_dir"])
        artifact = json.loads((output_dir / "model-output.json").read_text())
        self.assertIn('"secret_visible": false', artifact["text"])
        self.assertFalse(artifact["independent_acceptance"])
        self.assertEqual(artifact["actual_profile_id"], "model")
        self.assertEqual(result["result"]["model_binding"]["profile_digest"], profile_digest(config["profiles"][0]))
        self.assertFalse(result["target"]["program_completion_authorized"])
        self.assertIn("review", [work["phase"] for work in result["target"]["dispatchable"]])
        self.assertEqual(resolver.last_decision["status"], "selected")
        selected_path = next((self.base / "execution").glob("selection-*/selected.json"))
        bundle = selected_path.read_text()
        self.assertNotIn(str(self.base / "trust"), bundle)
        self.assertNotIn("must-never-reach-the-model", bundle)
        self.assertEqual(selected_path.stat().st_mode & 0o777, 0o600)
        prompt = json.loads(json.loads(bundle)["request"]["messages"][1]["content"])
        self.assertEqual(prompt["source_files"][0]["text"], "implemented = False\n")

    def test_actual_cli_routing_dispatches_without_separate_phase_file(self):
        config = self.config()
        routing_path, policy_path = self.base / "routing.json", self.base / "policy.json"
        routing_path.write_bytes(canonical(config))
        policy_path.write_bytes(canonical(self.policy))
        common = [sys.executable, "-m", "devgov", "--root", str(self.root), "host"]
        arguments = ["--database", str(self.base / "cli.sqlite"), "--trust-dir", str(self.base / "trust"),
                     "--policy", str(policy_path), "--routing", str(routing_path)]
        initialized = subprocess.run(common + ["init", "--implementer", "worker"] + arguments,
                                     cwd=self.base, capture_output=True, text=True, timeout=10)
        self.assertEqual(initialized.returncode, 0, initialized.stderr)
        executed = subprocess.run(common + ["run", "--max-steps", "1", "--max-seconds", "10"] + arguments,
                                  cwd=self.base, capture_output=True, text=True, timeout=15)
        self.assertEqual(executed.returncode, 0, executed.stderr)
        result = json.loads(executed.stdout)
        self.assertEqual(result["executed_steps"], 1)
        self.assertFalse(result["target"]["program_completion_authorized"])
        self.assertEqual((self.root / "src/app.py").read_text(), "implemented = True\n")
        reopened = subprocess.run(common + ["status"] + arguments, cwd=self.base,
                                  capture_output=True, text=True, timeout=10)
        self.assertEqual(reopened.returncode, 0, reopened.stderr)
        self.assertIn("review", [work["phase"] for work in json.loads(reopened.stdout)["dispatchable"]])

    def test_qualified_text_api_receives_scoped_source_and_creates_reviewable_artifact(self):
        observed = []
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                observed.append(request)
                body = canonical({"model": request["model"], "choices": [{"finish_reason": "stop", "message": {
                    "content": "Review finding: the supplied ready flag is still false; implement it and run acceptance."}}]})
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        profile = self.profile("text-api", execution_channel="local_api", transport={"type": "openai_compatible",
                               "base_url": "http://127.0.0.1:" + str(server.server_port) + "/v1"})
        config = self.config([profile])
        config["phases"]["implement"]["instructions"] = "Review the supplied files and draft actionable findings."
        host, _ = self.host(config)
        result = host.run_once("product", config["phases"])
        self.assertEqual(result["result"]["status"], "pass", result)
        self.assertEqual(len(observed), 1)
        source = json.loads(observed[0]["messages"][1]["content"])["source_files"][0]
        self.assertEqual(source["path"], "src/app.py")
        self.assertEqual(source["text"], "implemented = False\n")
        self.assertEqual(observed[0]["max_tokens"], 512)
        artifact = json.loads((Path(result["result"]["output_dir"]) / "model-output.json").read_text())
        self.assertIn("Review finding", artifact["text"])
        self.assertFalse(artifact["independent_acceptance"])
        self.assertEqual((self.root / "src/app.py").read_text(), "implemented = False\n")

    def test_missing_expired_tampered_or_unavailable_qualification_never_executes(self):
        mutations = {
            "unsigned": lambda c: c.update(evaluations=[c["evaluations"][0]["payload"]]),
            "expired": lambda c: c.update(evaluations=[self.evaluation(c["profiles"][0], expires_at=self.now)]),
            "tampered": lambda c: c["evaluations"][0]["payload"]["metrics"].update(independent_acceptance_rate=.5),
            "unavailable": lambda c: c["availability"][0].update(available=False),
            "stale": lambda c: c["availability"][0].update(expires_at=self.now),
            "disallowed": lambda c: c["phases"]["implement"]["model_request"].update(allowed_profile_ids=[]),
            "context": lambda c: c["phases"]["implement"]["model_request"].update(context_tokens=1000000),
        }
        for name, mutate in mutations.items():
            with self.subTest(name=name):
                config = self.config()
                mutate(config)
                host, resolver = self.host(config, name)
                result = host.run_once("product", config["phases"], now=self.now)
                self.assertFalse(result["executed"])
                self.assertEqual(resolver.last_decision["status"], "unqualified")
                self.assertEqual(result["target"]["queue_counts"], {"blocked_profile": 1})
                self.assertIsNotNone(result["target"]["next_wakeup_at"])
                self.assertEqual((self.root / "src/app.py").read_text(), "implemented = False\n")

    def test_model_text_from_independent_actor_cannot_accept_work(self):
        config = self.config([self.profile(), self.profile("review-model", "reviewer", REVIEW)])
        config["phases"]["implement"]["model_request"]["allowed_profile_ids"] = ["model"]
        config["phases"]["review"] = self.phase()
        config["phases"]["review"]["model_request"]["allowed_profile_ids"] = ["review-model"]
        host, _ = self.host(config)
        first = host.run_once("product", config["phases"])
        self.assertEqual(first["result"]["status"], "pass")
        second = host.run_once("product", config["phases"])
        self.assertEqual(second["phase"], "review", second)
        self.assertEqual(second["result"]["status"], "pass")
        self.assertEqual(host.db.execute("SELECT status FROM work WHERE phase='review'").fetchone()[0], "awaiting_evidence")
        self.assertFalse(second["target"]["program_completion_authorized"])
        self.assertEqual(host.db.execute("SELECT COUNT(*) FROM receipts").fetchone()[0], 0)

    def test_fallback_after_known_start_failure_is_qualified_and_actor_preserving(self):
        first = self.profile("a-missing", transport={"type": "command", "argv": [str(self.base / "absent-executable")]})
        second = self.profile("b-working")
        foreign = self.profile("c-different-principal", "reviewer")
        config = self.config([first, second, foreign])
        host, _ = self.host(config)
        result = host.run_once("product", config["phases"])
        self.assertEqual(result["result"]["status"], "pass", result)
        artifact = json.loads((Path(result["result"]["output_dir"]) / "model-output.json").read_text())
        self.assertEqual([a["profile_id"] for a in artifact["attempts"]], ["a-missing", "b-working"])
        self.assertEqual(artifact["actual_profile_id"], "b-working")
        self.assertEqual(result["result"]["model_binding"]["fallback_profile_ids"], ["b-working"])

    def test_nonzero_exit_or_uncertain_timeout_does_not_replay_via_fallback(self):
        for name, code in (("nonzero", "import sys; sys.exit(9)"),
                           ("timeout", "import time; time.sleep(10)")):
            with self.subTest(name=name):
                first = self.profile("a-failed", code=code, timeout_s=.2)
                second = self.profile("b-working")
                config = self.config([first, second])
                host, _ = self.host(config, name)
                result = host.run_once("product", config["phases"])
                self.assertNotEqual(result["result"]["status"], "pass")
                self.assertEqual((self.root / "src/app.py").read_text(), "implemented = False\n")
                self.assertFalse((Path(result["result"]["output_dir"]) / "model-output.json").exists())

    def test_bundle_tampering_or_expiration_is_rejected_before_any_execution(self):
        path, task_path, _ = self.selection()
        original = path.read_bytes()
        bundle = json.loads(original)
        bundle["request"]["max_tokens"] = 1
        path.write_bytes(canonical(bundle))
        with self.assertRaisesRegex(ValueError, "bundle was changed"):
            execute_selected(path, task_path, cwd=self.root)
        path.write_bytes(original)
        with self.assertRaisesRegex(ValueError, "expired before execution"):
            execute_selected(path, task_path, cwd=self.root, now=(self.clock + timedelta(hours=1)).isoformat())
        self.assertEqual((self.root / "src/app.py").read_text(), "implemented = False\n")

    def test_source_change_after_selection_rejects_stale_model_input(self):
        path, task_path, _ = self.selection()
        (self.root / "src/app.py").write_text("new change after model selection\n")
        with self.assertRaisesRegex(ValueError, "source changed before execution"):
            execute_selected(path, task_path, cwd=self.root)
        self.assertEqual((self.root / "src/app.py").read_text(), "new change after model selection\n")

    def test_outer_host_deadline_does_not_orphan_the_nested_model_process(self):
        code = ("import time; from pathlib import Path; "
                "Path('src/started.txt').write_text('started'); time.sleep(.8); "
                "Path('src/late.txt').write_text('must not survive host timeout')")
        config = self.config([self.profile(code=code)])
        config["phases"]["implement"]["timeout_s"] = .3
        host, _ = self.host(config)
        result = host.run_once("product", config["phases"])
        self.assertEqual(result["result"]["status"], "timeout", result)
        self.assertTrue((self.root / "src/started.txt").exists())
        time.sleep(.85)
        self.assertFalse((self.root / "src/late.txt").exists())

    def test_fallback_respects_aggregate_expected_cost_budget(self):
        first = self.profile("a-missing", cost_per_call=2,
                             transport={"type": "command", "argv": [str(self.base / "absent-executable")]})
        second = self.profile("b-working", cost_per_call=2)
        config = self.config([first, second])
        for i, profile in enumerate(config["profiles"]):
            metrics = deepcopy(config["evaluations"][i]["payload"]["metrics"])
            metrics["cost_per_accepted_task"] = 2
            config["evaluations"][i] = self.evaluation(profile, metrics=metrics)
        path, task_path, _ = self.selection(config)
        result = execute_selected(path, task_path, cwd=self.root)
        self.assertEqual(result["reason"], "fallback_budget_exhausted")
        self.assertEqual(len(result["attempts"]), 1)
        self.assertEqual((self.root / "src/app.py").read_text(), "implemented = False\n")

    def test_scope_and_policy_still_deny_a_qualified_model(self):
        config = self.config()
        self.policy["grants"] = []
        self.engine = PolicyEngine(self.policy, self.authority)
        host, resolver = self.host(config)
        result = host.run_once("product", config["phases"])
        self.assertEqual(resolver.last_decision["status"], "selected")
        self.assertFalse(result["executed"])
        self.assertEqual((self.root / "src/app.py").read_text(), "implemented = False\n")

    def test_candidate_cannot_own_routing_configuration_or_selected_state(self):
        with self.assertRaisesRegex(ValueError, "outside the candidate"):
            QualifiedProfileResolver(self.registry, self.config(), self.authority, config_path=self.root / "routing.json")
        with self.assertRaisesRegex(ValueError, "outside the candidate"):
            QualifiedProfileResolver(self.registry, self.config(), self.authority, execution_dir=self.root / "state")


if __name__ == "__main__":
    unittest.main()
