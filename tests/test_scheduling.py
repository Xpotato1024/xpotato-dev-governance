"""Executable acceptance of finite capacity, dependency and authority invariants."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from devgov.production_schema import validate_problem
from devgov.schedule_verify import verify_schedule
from devgov.scheduling import build_schedule


SOURCE = "a" * 64


def resource(identifier="worker", capacity=1, kind="renewable", **changes):
    return {"id": identifier, "kind": kind, "capacity": capacity, "calendar": [], **changes}


def order(identifier="order", **changes):
    return {"id": identifier, "target_id": identifier, "revision": "v1", "source_sha256": SOURCE,
            "scope_version": "scope-v1", "required_ids": ["requirement"], "priority": 0,
            "due_at": None, "created_at": 0, "released_at": None, "accepted_at": None,
            "implementers": [], **changes}


def mode(identifier="mode", duration=1, actor="worker", demands=None, **changes):
    return {"id": identifier, "actor": actor, "kind": "machine", "profile_id": "D0",
            "estimate_key": "fixture-v1", "duration_s": duration, "setup_s": 0,
            "demands": {"worker": 1} if demands is None else demands, "cost": 0,
            "eligible": True, "valid_until": None, "qualification_ref": None,
            "writes": False, "workspace_resource": None, **changes}


def operation(identifier, duration=1, *, order_id="order", phase="implement", actor="worker", demands=None, depends_on=None, **changes):
    produces = ["independent_acceptance"] if phase in {"review", "audit", "release"} else ["check_pass"] if phase == "verify" else ["artifact_ready"]
    return {"id": identifier, "order_id": order_id, "requirement_ids": ["requirement"], "phase": phase,
            "task_family": "fixture", "depends_on": depends_on or [], "produces": produces,
            "state": "pending", "not_before": 0, "events": {},
            "modes": [mode(duration=duration, actor=actor, demands=demands)], **changes}


def edge(identifier, event="artifact_ready"):
    return {"operation_id": identifier, "event": event}


def problem(operations=None, orders=None, resources=None, **changes):
    return {"schema_version": 1, "id": "program", "revision": "v1", "policy_snapshot": "policy-v1",
            "now": 0, "horizon_end": 100, "policy": {"wip_limit": 20, "freeze_until": 0, "dispatch_grace_s": 5},
            "orders": [order()] if orders is None else orders,
            "resources": [resource()] if resources is None else resources,
            "operations": [operation("work")] if operations is None else operations,
            "reservations": [], "planning_packages": [], **changes}


def rows(plan):
    return {row["operation_id"]: row for row in plan["reservations"]}


class SchedulingAcceptanceTests(unittest.TestCase):
    def assert_valid(self, p, plan):
        report = verify_schedule(p, plan)
        self.assertTrue(report["valid"], report["errors"])
        self.assertFalse(plan["permission_granted"])
        self.assertFalse(plan["program_completion_authorized"])

    def test_downstream_path_produces_11_not_21(self):
        p = problem([operation("A", 10, demands={"r1": 1}), operation("B", 1, demands={"r1": 1}),
                     operation("C", 10, depends_on=[edge("B")], demands={"r2": 1})], resources=[resource("r1"), resource("r2")])
        plan = build_schedule(p)
        self.assert_valid(p, plan)
        self.assertEqual(plan["objective"]["makespan"], 11)
        self.assertEqual(plan["lower_bound"], 11)
        self.assertEqual((rows(plan)["B"]["start"], rows(plan)["B"]["end"]), (0, 1))
        self.assertFalse(plan["diagnostics"]["optimality_proven"])
        self.assertEqual(plan, build_schedule(deepcopy(p)))

    def test_published_example_is_executable(self):
        p = json.loads((Path(__file__).resolve().parents[1] / "examples" / "production-plan.json").read_text())
        plan = build_schedule(p)
        self.assert_valid(p, plan)
        self.assertEqual(plan["objective"]["makespan"], 11)

    def test_reviewer_bottleneck_is_ten_hours(self):
        p = problem([operation("i1", 4, order_id="o1", actor="worker1", demands={"workers": 1}),
                     operation("i2", 4, order_id="o2", actor="worker2", demands={"workers": 1}),
                     operation("r1", 3, order_id="o1", phase="review", actor="reviewer", demands={"reviews": 1}, depends_on=[edge("i1")]),
                     operation("r2", 3, order_id="o2", phase="review", actor="reviewer", demands={"reviews": 1}, depends_on=[edge("i2")])],
                    orders=[order("o1"), order("o2")], resources=[resource("workers", 2), resource("reviews")])
        plan = build_schedule(p)
        self.assert_valid(p, plan)
        self.assertEqual(plan["objective"]["makespan"], 10)
        self.assertEqual(sorted(row["end"] for oid, row in rows(plan).items() if oid.startswith("r")), [7, 10])

    def test_future_reservation_allows_short_but_not_long_backfill(self):
        p = problem([operation("protected", 1), operation("long", 4), operation("short", 1)],
                    reservations=[{"operation_id": "protected", "mode_id": "mode", "start": 2, "end": 3, "state": "reserved", "frozen": True}])
        plan = build_schedule(p)
        self.assert_valid(p, plan)
        self.assertEqual(rows(plan)["short"]["start"], 0)
        self.assertEqual(rows(plan)["long"]["start"], 3)
        self.assertEqual(rows(plan)["protected"]["start"], 2)

    def test_two_admitted_orders_drain_reviews_without_new_wip_tokens(self):
        p = problem([operation("r1", 3, order_id="o1", phase="review", actor="reviewer"),
                     operation("r2", 3, order_id="o2", phase="review", actor="reviewer"),
                     operation("third", 1, order_id="o3", demands={"other": 1})],
                    orders=[order("o1", released_at=0, implementers=["w1"]), order("o2", released_at=0, implementers=["w2"]), order("o3")],
                    resources=[resource(), resource("other")])
        p["policy"]["wip_limit"] = 2
        plan = build_schedule(p)
        self.assert_valid(p, plan)
        self.assertEqual(plan["status"], "feasible")
        self.assertEqual(rows(plan)["third"]["start"], 3)
        self.assertEqual(rows(plan)["r2"]["end"], 6)

    def test_calendar_shared_resource_setup_and_quota_windows(self):
        p = problem([operation("one", 2, demands={"worker": 1, "api": 1}), operation("two", 2, demands={"worker": 1, "api": 1})],
                    resources=[resource(capacity=2, calendar=[{"start": 0, "end": 3, "capacity": 0}]), resource("api", kind="quota", window_s=10)])
        p["operations"][0]["modes"][0]["setup_s"] = 1
        plan = build_schedule(p)
        self.assert_valid(p, plan)
        starts = sorted(row["start"] for row in plan["reservations"])
        self.assertEqual(starts, [3, 13])
        self.assertEqual(rows(plan)["one"]["end"] - rows(plan)["one"]["start"], 3)

    def test_history_consumables_and_quota_are_not_forgotten(self):
        p = problem(resources=[resource(), resource("tokens", 3, kind="consumable", consumed=2), resource("api", kind="quota", window_s=10, charges=[{"at": -2, "amount": 1}])])
        p["operations"][0]["modes"][0]["demands"] = {"worker": 1, "tokens": 1, "api": 1}
        plan = build_schedule(p)
        self.assert_valid(p, plan)
        self.assertEqual(rows(plan)["work"]["start"], 8)
        p["resources"][1]["consumed"] = 3
        plan = build_schedule(p)
        self.assert_valid(p, plan)
        self.assertEqual(plan["status"], "unknown")
        self.assertNotEqual(plan["solver_status"], "INFEASIBLE")

    def test_independence_looks_across_orders_and_future_choices(self):
        p = problem([operation("implementation", modes=[mode(actor="bob"), mode(identifier="safe", actor="alice")]),
                     operation("review", order_id="other", phase="review", actor="bob", depends_on=[edge("implementation")])],
                    orders=[order(target_id="shared"), order("other", target_id="shared")])
        plan = build_schedule(p)
        self.assert_valid(p, plan)
        self.assertEqual(rows(plan)["implementation"]["actor"], "alice")
        self.assertEqual(rows(plan)["review"]["actor"], "bob")
        p["operations"][0]["modes"] = [mode(actor="bob")]
        plan = build_schedule(p)
        self.assert_valid(p, plan)
        self.assertTrue(plan["unscheduled"])
        self.assertNotEqual(plan["status"], "feasible")

    def test_unknown_implementer_set_and_expired_qualification_fail_closed(self):
        p = problem([operation("review", phase="review", actor="reviewer")])
        plan = build_schedule(p)
        self.assert_valid(p, plan)
        self.assertEqual(plan["unscheduled"][0]["reason"], "independent_actor_unavailable")
        p = problem([operation("work", 4, modes=[mode(duration=4, kind="model", profile_id="exact-profile", qualification_ref="qualified", valid_until=3)])])
        plan = build_schedule(p)
        self.assert_valid(p, plan)
        self.assertEqual(plan["status"], "unknown")

    def test_unknown_packages_durations_and_stale_evidence_remain_visible(self):
        p = problem([operation("unknown", None)])
        p["orders"][0]["required_ids"].append("research")
        p["planning_packages"] = [{"id": "package", "order_id": "order", "requirement_ids": ["research"], "owner": "owner", "next_review_at": 10, "budget_s": 30, "description": "unexpanded required research"}]
        plan = build_schedule(p)
        self.assert_valid(p, plan)
        self.assertFalse(plan["scope_complete"])
        self.assertIsNone(plan["order_completion"]["order"])
        self.assertEqual(plan["unscheduled"][0]["reason"], "unknown_duration")
        p = problem([operation("done", state="done", events={"artifact_ready": {"source_sha256": "b" * 64, "evidence_ref": "old", "observed_at": 0}}),
                     operation("consumer", depends_on=[edge("done")])])
        plan = build_schedule(p)
        self.assert_valid(p, plan)
        self.assertEqual(len(plan["unscheduled"]), 2)

    def test_uncertain_execution_holds_capacity_and_does_not_release_dependencies(self):
        p = problem([operation("uncertain", state="uncertain_execution"), operation("unrelated"), operation("dependent", depends_on=[edge("uncertain")])],
                    reservations=[{"operation_id": "uncertain", "mode_id": "mode", "start": -1, "end": 1, "state": "uncertain_execution", "frozen": False}])
        p["operations"][0]["not_before"] = -1
        plan = build_schedule(p)
        self.assert_valid(p, plan)
        self.assertEqual(rows(plan)["uncertain"]["end"], p["horizon_end"])
        self.assertEqual(len(plan["unscheduled"]), 2)
        self.assertIsNone(plan["order_completion"]["order"])

    def test_carried_artifact_dependency_binds_original_source_not_rewritten_identity(self):
        artifact = {"source_sha256": "b" * 64, "evidence_ref": "original-artifact", "observed_at": -2,
                    "carried_to_source_sha256": SOURCE, "carried_scope_version": "scope-v1", "source_transition_ref": "write",
                    "source_transitions": [{"from_source_sha256": "b" * 64, "source_sha256": SOURCE, "scope_version": "scope-v1", "attempt_id": "write", "evidence_ref": "transition", "observed_at": -1}]}
        p = problem([operation("producer", state="done", events={"artifact_ready": artifact}),
                     operation("consumer", depends_on=[{**edge("producer"), "source_sha256": "b" * 64}])])
        result = build_schedule(p)
        self.assert_valid(p, result)
        self.assertEqual(result["status"], "feasible")
        p["operations"][1]["depends_on"][0]["source_sha256"] = SOURCE
        result = build_schedule(p)
        self.assert_valid(p, result)
        self.assertEqual(result["unscheduled"][0]["reason"], "stale_dependency_source")

    def test_existing_live_hold_survives_expired_qualification_without_granting_a_new_run(self):
        for state in ("running", "uncertain_execution"):
            with self.subTest(state=state):
                p = problem([operation("existing", state=state, modes=[mode(kind="model", profile_id="exact", qualification_ref="previous-proof", eligible=False, valid_until=-1)]),
                             operation("unrelated", order_id="other", demands={"spare": 1})],
                            orders=[order(released_at=-2), order("other")], resources=[resource(), resource("spare")],
                            reservations=[{"operation_id": "existing", "mode_id": "mode", "start": -2, "end": 100, "state": state, "frozen": True}])
                p["operations"][0]["not_before"] = -2
                result = build_schedule(p)
                self.assert_valid(p, result)
                self.assertEqual(rows(result)["existing"]["end"], 100)
                self.assertEqual(rows(result)["unrelated"]["start"], 0)
                self.assertFalse(result["permission_granted"])
                p["operations"][0]["state"] = "pending"
                p["reservations"][0].update(state="reserved", start=1, end=2)
                reserved = build_schedule(p)
                self.assertFalse(reserved["verification"]["valid"])
                self.assertEqual(reserved["status"], "unknown")

    def test_fixed_capacity_loss_is_conflict_not_silent_reassignment(self):
        p = problem(resources=[resource(calendar=[{"start": 0, "end": 10, "capacity": 0}])],
                    reservations=[{"operation_id": "work", "mode_id": "mode", "start": 2, "end": 3, "state": "reserved", "frozen": True}])
        plan = build_schedule(p)
        self.assertFalse(plan["verification"]["valid"])
        self.assertEqual(plan["status"], "unknown")
        self.assertEqual(rows(plan)["work"]["start"], 2)

    def test_authorized_commitment_precedes_new_high_priority_order(self):
        p = problem([operation("promised", 5, order_id="baseline"), operation("new", 5, order_id="new")],
                    orders=[order("baseline"), order("new", priority=10)])
        p["policy"]["commitments"] = [{"order_id": "baseline", "due_at": 5, "authorization_ref": "immutable-record"}]
        plan = build_schedule(p)
        self.assert_valid(p, plan)
        self.assertEqual(rows(plan)["promised"]["start"], 0)
        self.assertEqual(plan["objective"]["commitment_tardiness"], 0)

    def test_replay_uses_baseline_modes_and_rank_not_sample_hindsight(self):
        p = problem([operation("short", 1), operation("long", 10)])
        p["policy"]["replay"] = {"order": ["short", "long"], "modes": {"short": "mode", "long": "mode"}}
        plan = build_schedule(p)
        self.assert_valid(p, plan)
        self.assertEqual(rows(plan)["short"]["start"], 0)
        self.assertEqual(rows(plan)["long"]["start"], 1)

    def test_independent_verifier_rejects_tampering_and_omitted_work(self):
        p = problem([operation("one", 4), operation("two", 2)])
        original = build_schedule(p)
        for mutation in ("overlap", "omit", "authority", "binding", "duration", "completion", "lower_bound", "optimality"):
            plan = deepcopy(original)
            if mutation == "overlap":
                plan["reservations"][1]["start"] = 0
                plan["reservations"][1]["end"] = 2
            elif mutation == "omit":
                plan["reservations"].pop()
            elif mutation == "authority":
                plan["permission_granted"] = True
            elif mutation == "binding":
                plan["input_digest"] = "0" * 64
            elif mutation == "duration":
                plan["reservations"][0]["end"] += 1
            elif mutation == "completion":
                plan["order_completion"]["order"] = 1
            elif mutation == "lower_bound":
                plan["lower_bound"] = 100
            else:
                plan["solver_status"] = "OPTIMAL"
            with self.subTest(mutation=mutation):
                self.assertFalse(verify_schedule(p, plan)["valid"])

    def test_expired_or_future_expiring_evidence_needs_revalidation(self):
        p = problem([operation("done", state="done", events={"artifact_ready": {"source_sha256": SOURCE, "evidence_ref": "short-lived", "observed_at": -2, "expires_at": -1}}),
                     operation("consumer", depends_on=[edge("done")])])
        result = build_schedule(p)
        self.assert_valid(p, result)
        self.assertEqual(len(result["unscheduled"]), 2)
        p["operations"][0]["events"]["artifact_ready"]["expires_at"] = 2
        p["operations"][1]["not_before"] = 3
        result = build_schedule(p)
        self.assert_valid(p, result)
        self.assertNotEqual(result["status"], "feasible")
        p["operations"][1]["not_before"] = 0
        p["operations"][1]["modes"][0]["duration_s"] = 3
        result = build_schedule(p)
        self.assertEqual(result["status"], "unknown")
        self.assertTrue(any("expires before modeled order acceptance" in error for error in result["verification"]["errors"]))

    def test_parallel_isolated_writes_require_integration_and_current_source_review(self):
        writer_modes = lambda workspace, actor: [mode(duration=4, actor=actor, demands={workspace: 1}, writes=True, workspace_resource=workspace)]
        p = problem([operation("left", modes=writer_modes("left-tree", "left-worker")),
                     operation("right", modes=writer_modes("right-tree", "right-worker")),
                     operation("review", phase="review", actor="reviewer", demands={"reviewer": 1})],
                    resources=[resource("left-tree"), resource("right-tree"), resource("main"), resource("reviewer")])
        serial = build_schedule(p)
        self.assert_valid(p, serial)
        self.assertEqual(serial["objective"]["makespan"], 9)
        self.assertEqual(rows(serial)["review"]["start"], 8)
        p["operations"].append(operation("integrate", phase="integrate", modes=[mode(duration=1, actor="integrator", demands={"main": 1}, writes=True, workspace_resource="main")], depends_on=[edge("left"), edge("right")]))
        plan = build_schedule(p)
        self.assert_valid(p, plan)
        self.assertEqual(rows(plan)["left"]["start"], 0)
        self.assertEqual(rows(plan)["right"]["start"], 0)
        self.assertEqual(rows(plan)["integrate"]["start"], 4)
        self.assertEqual(rows(plan)["review"]["start"], 5)
        forged = deepcopy(plan)
        for row in forged["reservations"]:
            if row["operation_id"] == "review":
                row["start"], row["end"] = 0, 1
        report = verify_schedule(p, forged)
        self.assertTrue(any("full-source acceptance" in error for error in report["errors"]))

    def test_old_acceptance_cannot_cover_future_source_changes(self):
        p = problem([operation("old-review", phase="review", actor="reviewer", state="done", events={"independent_acceptance": {"source_sha256": SOURCE, "evidence_ref": "trusted-old", "observed_at": 0}}),
                     operation("edit", modes=[mode(writes=True, workspace_resource="worker")])], orders=[order(implementers=["worker"])])
        plan = build_schedule(p)
        self.assertEqual(plan["status"], "unknown")
        self.assertTrue(any("scheduled revalidation" in error for error in plan["verification"]["errors"]))
        p["operations"].append(operation("new-review", phase="review", actor="reviewer", depends_on=[edge("edit")]))
        plan = build_schedule(p)
        self.assert_valid(p, plan)
        self.assertEqual(plan["status"], "feasible")

    def test_full_ledger_has_no_frontier_display_limit(self):
        p = problem([operation("op-" + str(index), 1) for index in range(150)], horizon_end=200)
        plan = build_schedule(p)
        self.assert_valid(p, plan)
        self.assertEqual(len(plan["reservations"]), 150)
        self.assertEqual(plan["order_completion"]["order"], 150)


if __name__ == "__main__":
    unittest.main()
