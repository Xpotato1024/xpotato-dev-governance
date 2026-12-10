"""Real optional CP-SAT solves; the independent verifier remains the oracle."""
from copy import deepcopy
import importlib.util
import unittest
from unittest.mock import patch

from devgov.scheduling import build_schedule
from devgov.schedule_verify import verify_schedule
from test_scheduling import edge, mode, operation, order, problem, resource, rows


@unittest.skipUnless(importlib.util.find_spec("ortools"), "optional ortools not installed")
class CPSchedulingTests(unittest.TestCase):
    def assert_valid_cp(self, p, result):
        self.assertEqual(result["method"], "cp-sat", result.get("diagnostics"))
        self.assertTrue(verify_schedule(p, result)["valid"], result)
        self.assertIn(result["solver_status"], {"FEASIBLE", "OPTIMAL"})

    def test_real_solver_proves_abc_fixed_model_and_records_parameters(self):
        p = problem([operation("A", 10, demands={"r1": 1}), operation("B", 1, demands={"r1": 1}),
                     operation("C", 10, depends_on=[edge("B")], demands={"r2": 1})], resources=[resource("r1"), resource("r2")])
        result = build_schedule(p, method="cp-sat", max_seconds=5)
        self.assert_valid_cp(p, result)
        self.assertEqual(result["objective"]["makespan"], 11)
        self.assertEqual(result["solver_status"], "OPTIMAL")
        settings = result["diagnostics"]["optimization"]["settings"]
        self.assertEqual(settings["num_search_workers"], 1)
        self.assertEqual(settings["seed"], 0)
        self.assertTrue(settings["solver_version"])
        self.assertEqual(len(settings["model_sha256"]), 64)

    def test_model_enforces_calendar_rolling_quota_and_consumable_history(self):
        p = problem([operation("a", 2, demands={"worker": 1, "api": 1, "budget": 1}),
                     operation("b", 2, demands={"worker": 1, "api": 1, "budget": 1})],
                    resources=[resource(capacity=2, calendar=[{"start": 0, "end": 3, "capacity": 0}]),
                               resource("api", kind="quota", window_s=5, charges=[{"at": -1, "amount": 1}]),
                               resource("budget", 3, kind="consumable", consumed=1)])
        result = build_schedule(p, method="cp-sat", max_seconds=3)
        self.assert_valid_cp(p, result)
        self.assertEqual(sorted(row["start"] for row in result["reservations"]), [4, 9])
        self.assertEqual(result["objective"]["makespan"], 11)

    def test_order_wip_and_current_future_actor_exclusion(self):
        p = problem([operation("i", 2, modes=[mode(duration=2, actor="reviewer"), mode(identifier="safe", duration=2, actor="worker")]),
                     operation("r", 1, phase="review", actor="reviewer", depends_on=[edge("i")]),
                     operation("new", 2, order_id="second", demands={"spare": 1})],
                    orders=[order(), order("second")], resources=[resource(), resource("spare")])
        p["policy"]["wip_limit"] = 1
        result = build_schedule(p, method="cp-sat", max_seconds=3)
        self.assert_valid_cp(p, result)
        self.assertEqual(rows(result)["i"]["actor"], "worker")
        first_start, first_end = rows(result)["i"]["start"], rows(result)["r"]["end"]
        second = rows(result)["new"]
        self.assertTrue(second["end"] <= first_start or second["start"] >= first_end)
        self.assertEqual(result["objective"]["makespan"], 5)

    def test_fixed_reservation_backfill_and_qualification_freshness(self):
        p = problem([operation("fixed", 1), operation("short", 1), operation("long", 4)],
                    reservations=[{"operation_id": "fixed", "mode_id": "mode", "start": 2, "end": 3, "state": "reserved", "frozen": True}])
        p["operations"][2]["modes"].append(mode(identifier="expired-fast", duration=1, valid_until=0))
        result = build_schedule(p, method="cp-sat", max_seconds=3)
        self.assert_valid_cp(p, result)
        self.assertEqual(rows(result)["fixed"]["start"], 2)
        self.assertEqual(rows(result)["long"]["start"], 3)
        self.assertLessEqual(rows(result)["short"]["end"], 2)
        self.assertEqual(rows(result)["long"]["mode_id"], "mode")

    def test_commitments_lexicographic_before_requested_dates(self):
        p = problem([operation("p", 5), operation("urgent", 5, order_id="urgent")],
                    orders=[order(), order("urgent", priority=100, due_at=5)])
        p["policy"]["commitments"] = [{"order_id": "order", "due_at": 5, "authorization_ref": "baseline-record"}]
        result = build_schedule(p, method="cp-sat", max_seconds=3)
        self.assert_valid_cp(p, result)
        self.assertEqual(rows(result)["p"]["start"], 0)
        self.assertEqual(result["objective"]["commitment_tardiness"], 0)
        self.assertEqual(result["objective"]["weighted_tardiness"], 505)

    def test_source_writes_serialize_without_integration_and_review_follows(self):
        p = problem([operation("left", modes=[mode(duration=3, actor="left-worker", demands={"left": 1}, writes=True, workspace_resource="left")]),
                     operation("right", modes=[mode(duration=3, actor="right-worker", demands={"right": 1}, writes=True, workspace_resource="right")]),
                     operation("review", phase="review", actor="reviewer", demands={"reviewer": 1})],
                    resources=[resource("left"), resource("right"), resource("reviewer")])
        result = build_schedule(p, method="cp-sat", max_seconds=3)
        self.assert_valid_cp(p, result)
        self.assertEqual(result["objective"]["makespan"], 7)
        self.assertEqual(rows(result)["review"]["start"], 6)

    def test_real_infeasible_model_distinct_from_greedy_unknown(self):
        p = problem([operation("a", 3), operation("b", 3)], horizon_end=5)
        self.assertNotEqual(build_schedule(p)["status"], "infeasible")
        result = build_schedule(p, method="cp-sat", max_seconds=3)
        self.assertEqual(result["solver_status"], "INFEASIBLE")
        self.assertEqual(result["status"], "infeasible")
        self.assertEqual(len(result["reservations"]) + len(result["unscheduled"]), 2)

    def test_budget_timeout_returns_separately_verified_feasible_fallback(self):
        p = problem([operation("work", 2)])
        result = build_schedule(p, method="cp-sat", max_seconds=1e-9)
        self.assertEqual(result["method"], "sgs-fallback")
        self.assertEqual(result["status"], "feasible")
        self.assertTrue(result["verification"]["valid"])
        self.assertEqual(result["diagnostics"]["optimization"]["status"], "UNKNOWN")

    def test_unresolved_duration_is_unknown_never_optimizer_infeasible(self):
        result = build_schedule(problem([operation("unknown", None)]), method="cp-sat", max_seconds=1)
        self.assertEqual(result["status"], "unknown")
        self.assertNotEqual(result["solver_status"], "INFEASIBLE")

    def test_invalid_optimizer_candidate_never_reaches_dispatch(self):
        p = problem()
        from devgov.schedule_verify import verify_schedule as actual_verify
        def reject_cp(problem, plan):
            if plan["method"] == "cp-sat":
                return {"valid": False, "errors": ["injected independent rejection"]}
            return actual_verify(problem, plan)
        with patch("devgov.schedule_verify.verify_schedule", side_effect=reject_cp):
            result = build_schedule(p, method="cp-sat", max_seconds=3)
        self.assertEqual(result["method"], "sgs-fallback")
        self.assertTrue(actual_verify(p, result)["valid"])
        self.assertEqual(result["diagnostics"]["optimization"]["status"], "MODEL_INVALID")


if __name__ == "__main__":
    unittest.main()
