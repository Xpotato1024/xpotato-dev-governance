from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from devgov.models import choose_profile, profile_digest, recovery_action, run_evaluation


NOW = "2026-12-10T00:00:00Z"
LATER = "2026-12-11T00:00:00Z"


def profile(identifier="worker", cost=1):
    return {"id": identifier, "model_id": "fixture-model", "model_version": "fixture-v1",
            "harness_version": "test-harness-v1", "reasoning_effort": "low", "execution_channel": "cli",
            "roles": ["worker", "independent_reviewer"], "task_classes": ["T1", "T2", "T3"],
            "capabilities": ["code"], "context_tokens": 8192, "actor": identifier,
            "data_policies": ["public", "private"], "transport": {"type": "command", "argv": ["fixture"]},
            "cost_per_call": cost}


def task():
    return {"target_id": "product", "revision": "candidate", "snapshot": "policy",
            "task_class": "T2", "task_family": "small-fix", "evaluation_suite_version": "suite-v1",
            "role": "worker", "required_capabilities": ["code"], "context_tokens": 100,
            "max_cost": 10, "max_latency_s": 30, "min_samples": 2}


def availability(p):
    return {"profile_id": p["id"], "profile_digest": profile_digest(p), "available": True,
            "observed_at": NOW, "expires_at": LATER, "active_count": 0}


def evaluation(p, cost=1, latency=10):
    t = task()
    return {"id": "eval-" + p["id"], "kind": "model_evaluation",
            **{k: t[k] for k in ("target_id", "revision", "snapshot", "task_class", "task_family", "evaluation_suite_version")},
            "profile_digest": profile_digest(p), "runner_actor": p["actor"], "evaluator_actor": "reviewer",
            "sample_count": 5, "issued_at": NOW, "expires_at": LATER, "evidence_ref": "fixture-results",
            "metrics": {"cost_unit": "USD", "independent_acceptance_rate": 1,
                        "contract_violation_rate": 0, "tool_failure_rate": 0,
                        "cost_per_accepted_task": cost, "p95_end_to_end_s": latency}}


def verifier(payload, expected, now):
    # Explicit trusted test boundary; raw production metrics have no such callback.
    return {"actor": "reviewer", "roles": ["independent_reviewer"], "payload": payload}


class ModelRoutingTests(unittest.TestCase):
    def setUp(self):
        self.p, self.t = profile(), task()
        self.e, self.a = evaluation(self.p), availability(self.p)

    def select(self, verify=verifier):
        return choose_profile(self.t, [self.p], [self.e], [self.a], NOW, verify)

    def test_deterministic_tasks_bypass_models_and_qualification(self):
        r = choose_profile({"role": "runner", "task_class": "D0"}, [], [], [], NOW)
        self.assertEqual(r["status"], "deterministic")
        self.assertIsNone(r["selected_profile_id"])
        self.assertFalse(r["permission_granted"])

    def test_raw_metrics_never_qualify_without_trust_boundary(self):
        self.assertEqual(self.select(None)["status"], "unqualified")
        self.assertEqual(self.select()["selected_profile_id"], "worker")

    def test_rejects_each_changed_qualification_binding(self):
        for key in ("profile_digest", "revision", "snapshot", "task_family", "evaluation_suite_version"):
            with self.subTest(key=key):
                original = self.e[key]
                self.e[key] = "different"
                self.assertEqual(self.select()["status"], "unqualified")
                self.e[key] = original

    def test_profile_harness_effort_and_model_revision_invalidate_evidence(self):
        for key in ("harness_version", "reasoning_effort", "model_version", "execution_channel"):
            with self.subTest(key=key):
                old = self.p[key]
                self.p[key] = "changed"
                self.a = availability(self.p)
                self.assertEqual(self.select()["status"], "unqualified")
                self.p[key] = old

    def test_evaluation_expiry_and_future_issue_are_rejected(self):
        self.e["expires_at"] = NOW
        self.assertEqual(self.select()["status"], "unqualified")
        self.e["expires_at"], self.e["issued_at"] = LATER, LATER
        self.assertEqual(self.select()["status"], "unqualified")

    def test_stale_or_busy_availability_cannot_dispatch(self):
        for change in ({"expires_at": NOW}, {"available": False}, {"active_count": 1}, {"profile_digest": "old"}):
            with self.subTest(change=change):
                self.a = {**availability(self.p), **change}
                self.assertEqual(self.select()["status"], "unqualified")

    def test_hard_capability_context_and_data_constraints(self):
        for change in ({"required_capabilities": ["vision"]}, {"context_tokens": 8193},
                       {"output_tokens": 4097}, {"input_bytes": 4 * 1024 * 1024 + 1},
                       {"data_policy": "secret"}, {"allowed_channels": ["api"]},
                       {"allowed_profile_ids": []}):
            with self.subTest(change=change):
                self.t = {**task(), **change}
                self.assertEqual(self.select()["status"], "unqualified")

    def test_self_review_and_self_evaluation_are_rejected(self):
        self.t.update(role="independent_reviewer", implementers=["worker"])
        self.assertEqual(self.select()["status"], "unqualified")
        self.t = task()
        self.e["evaluator_actor"] = "worker"
        self.assertEqual(self.select()["status"], "unqualified")

    def test_acceptance_samples_violation_cost_latency_and_currency(self):
        variants = [{"independent_acceptance_rate": .9}, {"contract_violation_rate": .01},
                    {"cost_per_accepted_task": 11}, {"p95_end_to_end_s": 31}, {"cost_unit": "JPY"}]
        for metric in variants:
            with self.subTest(metric=metric):
                self.e = evaluation(self.p)
                self.e["metrics"].update(metric)
                self.assertEqual(self.select()["status"], "unqualified")
        self.e = evaluation(self.p)
        self.e["sample_count"] = 1
        self.assertEqual(self.select()["status"], "unqualified")

    def test_latest_failed_evaluation_cannot_be_overridden_by_older_pass(self):
        old = deepcopy(self.e)
        old["issued_at"] = "2026-12-09T00:00:00Z"
        self.e["metrics"]["independent_acceptance_rate"] = 0
        r = choose_profile(self.t, [self.p], [old, self.e], [self.a], NOW, verifier)
        self.assertEqual(r["status"], "unqualified")

    def test_zero_acceptance_does_not_qualify_even_if_threshold_is_zero(self):
        self.t["min_acceptance_rate"] = 0
        self.e["metrics"]["independent_acceptance_rate"] = 0
        self.assertEqual(self.select()["status"], "unqualified")

    def test_cost_latency_objective_and_pinned_fallbacks(self):
        fast, cheap = profile("fast"), profile("cheap")
        values = [evaluation(fast, 2, 1), evaluation(cheap, 1, 10)]
        observations = [availability(fast), availability(cheap)]
        result = choose_profile(self.t, [fast, cheap], values, observations, NOW, verifier)
        self.assertEqual(result["selected_profile_id"], "cheap")
        self.t["cost_per_second"] = 1
        result = choose_profile(self.t, [fast, cheap], values, observations, NOW, verifier)
        self.assertEqual(result["selected_profile_id"], "fast")
        self.assertEqual(result["fallback_profile_ids"], ["cheap"])
        self.assertFalse(result["permission_granted"])

    def test_tool_failure_routes_to_execution_repair_without_model_upgrade(self):
        self.t["failure"] = {"cause": "L3B", "attempts": 0}
        result = self.select()
        self.assertEqual(result["status"], "needs_diagnosis")
        self.assertEqual(result["recovery"]["action"], "repair_execution")
        self.assertFalse(result["recovery"]["switch_model_eligible"])
        self.assertEqual(recovery_action("L3A", 2)["action"], "replan_or_investigate")

    def test_duplicate_profiles_and_nonfinite_budgets_are_invalid(self):
        with self.assertRaises(ValueError):
            choose_profile(self.t, [self.p, self.p], [], [], NOW)
        self.t["max_cost"] = float("nan")
        with self.assertRaises(ValueError):
            self.select()

    def test_real_samples_and_independent_oracle_produce_unsigned_evidence(self):
        suite = {**self.t, "id": "suite-run", "evaluator_actor": "reviewer",
                 "cases": [{"id": "yes", "request": {"answer": "yes"}},
                           {"id": "no", "request": {"answer": "no"}}]}
        calls = []
        def runner(p, request):
            calls.append(request)
            return {"status": "ok", "text": request["answer"], "cost": .5}
        def oracle(case, result):
            return {"accepted": result["text"] == "yes", "contract_violation": False}
        payload = run_evaluation(self.p, suite, runner, oracle, NOW, LATER)
        self.assertEqual(len(calls), 2)
        self.assertEqual(payload["metrics"]["independent_acceptance_rate"], .5)
        self.assertEqual(payload["metrics"]["cost_per_accepted_task"], 1)
        self.assertNotIn("signature", payload)
        self.assertEqual(payload["profile_digest"], profile_digest(self.p))

    def test_unknown_cost_is_not_silently_free(self):
        suite = {**self.t, "id": "suite-run", "evaluator_actor": "reviewer",
                 "cases": [{"id": "one", "request": {}}]}
        with self.assertRaisesRegex(ValueError, "cost"):
            run_evaluation(self.p, suite, lambda p, r: {"status": "ok"},
                           lambda c, r: {"accepted": True, "contract_violation": False}, NOW, LATER)

    def test_actual_signed_evaluation_can_route_and_tampering_cannot(self):
        from devgov.policy import EvidenceAuthority
        with tempfile.TemporaryDirectory() as directory:
            authority = EvidenceAuthority.create(Path(directory) / "trust", "fixture-project", {
                "reviewer": {"roles": ["independent_reviewer"]}, "worker": {"roles": ["worker"]}})
            signed = authority.sign("reviewer", self.e, NOW)
            result = choose_profile(self.t, [self.p], [signed], [self.a], NOW, authority.verify_receipt)
            self.assertEqual(result["status"], "selected")
            signed["payload"]["metrics"]["cost_per_accepted_task"] = 0
            result = choose_profile(self.t, [self.p], [signed], [self.a], NOW, authority.verify_receipt)
            self.assertEqual(result["status"], "unqualified")

    def test_pinned_corpus_qualification_can_be_reused_for_a_new_candidate(self):
        self.t["qualification_binding"] = {k: self.e[k] for k in ("target_id", "revision", "snapshot")}
        self.t["revision"] = "new-candidate"
        self.assertEqual(self.select()["status"], "selected")


if __name__ == "__main__":
    unittest.main()
