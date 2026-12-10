"""Independent scheduling/forecast oracles, bounded to small simulation graphs.

The hand-calculated timelines test accepted lead time, finite review/WIP, shared
risk dependence, unresolved tails and temporal calibration leakage. Synthetic
fixtures establish behavior, not accuracy on actual development deliveries.
"""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from devgov.forecast import (assess_commitment, forecast_completion,
                             forecast_report_digest)
from devgov.scheduling import build_schedule


NOW = 1000
SOURCE = "a" * 64


def order(identifier="order"):
    return {"id": identifier, "target_id": identifier, "revision": "r1",
            "scope_version": "s1", "source_sha256": SOURCE, "required_ids": ["accepted"],
            "priority": 1, "due_at": NOW + 100, "created_at": NOW - 20,
            "released_at": None, "accepted_at": None, "implementers": []}


def operation(identifier="work", *, owner="order", duration=4, phase="verify", resource="worker",
              actor="worker", predecessors=()):
    return {"id": identifier, "order_id": owner, "requirement_ids": ["accepted"],
            "phase": phase, "state": "pending", "task_family": phase, "not_before": NOW,
            "depends_on": [{"operation_id": predecessor, "event": event}
                           for predecessor, event in predecessors],
            "produces": ["independent_acceptance" if phase in {"review", "release"} else
                         "artifact_ready" if phase == "implement" else "check_pass"],
            "events": {}, "modes": [{"id": "mode", "actor": actor, "kind": "machine",
              "profile_id": "machine-1", "estimate_key": identifier, "duration_s": duration,
              "setup_s": 0, "demands": {resource: 1}, "cost": 0, "eligible": True,
              "valid_until": None, "qualification_ref": None, "writes": False,
              "workspace_resource": None}]}


def problem(operations=None, orders=None, wip=2):
    return {"schema_version": 1, "id": "forecast-fixture", "revision": "scope-r1",
            "policy_snapshot": "policy-1", "now": NOW, "horizon_end": NOW + 1000,
            "policy": {"wip_limit": wip, "freeze_until": NOW, "dispatch_grace_s": 10},
            "orders": orders or [order()], "operations": operations or [operation()],
            "resources": [{"id": "worker", "kind": "renewable", "capacity": 2, "calendar": []},
                          {"id": "reviewer", "kind": "renewable", "capacity": 1, "calendar": []}],
            "reservations": [], "planning_packages": []}


def data():
    return {"schema_version": 1, "model_version": "model-1", "data_version": "observations-1",
            "scope_class": "small-change", "observations": [], "scenarios": [],
            "shared_risks": [], "calibration_records": []}


def commitment_problem():
    p = problem([operation(), operation("release", duration=1, phase="release", resource="reviewer",
                                       actor="release-authority", predecessors=[("work", "check_pass")])])
    p["orders"][0]["acceptance_operation_id"] = "release"
    p["orders"][0]["implementers"] = ["original-author"]
    return p


def observation(identifier, duration, *, outcome="accepted", key="work", family="verify", recovery=None):
    row = {"id": identifier, "estimate_key": key, "task_family": family, "profile_id": "machine-1",
           "scope_class": "small-change", "duration_s": duration, "outcome": outcome,
           "observed_at": NOW - 1, "evidence_ref": "fixture-observation:" + identifier}
    if recovery is not None:
        row["recovery_s"] = recovery
    return row


def history(count=30, families=None):
    result = []
    for index in range(count):
        issued = 100 + index * 10
        result.append({"id": "past-forecast-" + str(index), "outcome_id": "past-delivery-" + str(index),
                       "issued_at": issued, "observed_at": issued + 9, "actual_completion_at": issued + 6,
                       "model_version": "model-1", "data_version": "observations-1", "scope_class": "small-change",
                       "method": "sgs", "policy_snapshot": "policy-1", "task_families": families or ["verify"],
                       "profile_ids": ["machine-1"], "forecast_source_sha256": SOURCE,
                       "outcome_source_sha256": SOURCE, "forecast_scope_version": "past-scope",
                       "outcome_scope_version": "past-scope", "training_observation_ids": [],
                       "training_cutoff_at": issued - 1,
                       "quantiles": {"0.5": issued + 4, "0.9": issued + 10, "0.95": issued + 12},
                       "evidence_ref": "held-out-fixture:" + str(index)})
    return result


class ProductionForecastTests(unittest.TestCase):
    def forecast(self, p=None, d=None, count=40):
        return forecast_completion(p or problem(), d or data(), simulations=count, seed=7)

    def test_full_acceptance_includes_serial_reviewer_bottleneck(self):
        operations = []
        for index in (1, 2):
            owner = "order-" + str(index)
            implementation = "implement-" + str(index)
            operations.append(operation(implementation, owner=owner, duration=4, phase="implement",
                                        actor="implementer-" + str(index)))
            operations.append(operation("review-" + str(index), owner=owner, duration=3, phase="review",
                                        resource="reviewer", actor="independent",
                                        predecessors=[(implementation, "artifact_ready")]))
        p = problem(operations, [order("order-1"), order("order-2")])
        report = self.forecast(p, count=20)
        self.assertEqual(set(report["program_completion"]["completion_samples"]), {NOW + 10})
        self.assertEqual(sorted(row["conditional_quantiles"]["0.5"] for row in report["order_completion"].values()),
                         [NOW + 7, NOW + 10])
        p["policy"]["wip_limit"] = 1
        constrained = self.forecast(p, count=20)
        self.assertEqual(set(constrained["program_completion"]["completion_samples"]), {NOW + 14})

    def test_project_quantile_is_from_joint_completion_not_sum_of_task_quantiles(self):
        p = problem([operation("a", duration=1), operation("b", duration=1, predecessors=[("a", "check_pass")])])
        d = data()
        d["scenarios"] = [{"estimate_key": key, "samples_s": [1] * 18 + [100], "evidence_ref": "tail-assumption"}
                          for key in ("a", "b")]
        report = self.forecast(p, d, count=200)
        self.assertEqual(report["program_completion"]["conditional_quantiles"]["0.95"], NOW + 101)
        self.assertNotEqual(report["program_completion"]["conditional_quantiles"]["0.95"], NOW + 200)

    def test_shared_risk_is_one_draw_for_all_affected_operations(self):
        p = problem([operation("a", duration=1), operation("b", duration=1, predecessors=[("a", "check_pass")])])
        d = data()
        d["shared_risks"] = [{"id": "common-spec-error", "probability": 0.5, "delay_s": 9,
                              "operation_ids": ["a", "b"], "evidence_ref": "joint-risk-assumption"}]
        correlated = self.forecast(p, d, count=40)
        self.assertEqual(set(correlated["program_completion"]["completion_samples"]), {NOW + 2, NOW + 20})
        self.assertGreater(correlated["risk_occurrences"]["common-spec-error"], 0)
        independent = data()
        independent["scenarios"] = [{"estimate_key": key, "samples_s": [1, 10], "evidence_ref": "independent-assumption"}
                                    for key in ("a", "b")]
        result = self.forecast(p, independent, count=40)
        self.assertIn(NOW + 11, result["program_completion"]["completion_samples"])

    def test_common_resource_outage_changes_calendar_once(self):
        p = problem([operation("a", duration=2), operation("b", duration=2)])
        d = data()
        d["shared_risks"] = [{"id": "provider-down", "kind": "outage", "probability": 1,
                              "resource_ids": ["worker"], "start_at": NOW, "duration_s": 5,
                              "evidence_ref": "outage-assumption"}]
        result = self.forecast(p, d, count=20)
        self.assertEqual(set(result["program_completion"]["completion_samples"]), {NOW + 7})

    def test_failures_timeouts_and_censoring_keep_unknown_probability_mass(self):
        d = data()
        d["observations"] = [observation("success", 5), observation("failure", 2, outcome="failed"),
                             observation("timeout", 3, outcome="timed_out"),
                             observation("unfinished", 4, outcome="censored")]
        report = self.forecast(d=d, count=40)
        result = report["order_completion"]["order"]
        self.assertGreater(result["unknown_samples"], 0)
        self.assertGreater(result["completed_samples"], 0)
        self.assertIsNone(result["on_time_probability"])
        self.assertIsNone(result["conditional_quantiles"]["0.9"])
        self.assertLess(result["on_time_probability_bounds"]["lower"], 1)
        self.assertEqual(result["on_time_probability_bounds"]["upper"], 1)
        self.assertEqual(report["duration_provenance"][0]["outcome_counts"],
                         {"accepted": 1, "censored": 1, "failed": 1, "timed_out": 1})

    def test_explicit_recovery_keeps_failure_elapsed_time_and_tail_assumption(self):
        d = data()
        d["observations"] = [observation("failure", 2, outcome="failed", recovery=3),
                             observation("timeout", 4, outcome="timed_out", recovery=3),
                             observation("unfinished", 4, outcome="censored")]
        d["scenarios"] = [{"estimate_key": "work", "recovery_samples_s": [6], "evidence_ref": "tail-assumption"}]
        report = self.forecast(d=d, count=40)
        self.assertEqual(set(report["program_completion"]["completion_samples"]), {NOW + 5, NOW + 7, NOW + 10})
        self.assertEqual(report["calibration"]["status"], "uncalibrated")

    def test_unknown_scope_and_unknown_duration_are_never_zero(self):
        p = problem()
        p["orders"][0]["required_ids"].append("research")
        p["planning_packages"] = [{"id": "unknown-research", "order_id": "order", "requirement_ids": ["research"],
                                   "owner": "researcher", "next_review_at": NOW + 10, "budget_s": 10,
                                   "description": "Discover required integration work"}]
        scoped = self.forecast(p, count=20)
        self.assertFalse(scoped["scope_complete"])
        self.assertEqual(scoped["status"], "unknown")
        self.assertEqual(scoped["program_completion"]["completed_samples"], 0)
        p = problem([operation(duration=None)])
        duration = self.forecast(p, count=20)
        self.assertEqual(duration["status"], "unknown")
        self.assertIsNone(duration["program_completion"]["conditional_quantiles"]["0.5"])

    def test_running_duration_is_conditioned_on_elapsed_work(self):
        p = problem([operation(duration=10)])
        p["now"] = NOW + 7
        p["policy"]["freeze_until"] = p["now"]
        p["operations"][0]["state"] = "running"
        p["orders"][0]["released_at"] = NOW
        p["reservations"] = [{"operation_id": "work", "mode_id": "mode", "start": NOW,
                              "end": NOW + 10, "state": "running", "frozen": True}]
        d = data()
        d["observations"] = [observation("short", 5), observation("long", 10)]
        report = self.forecast(p, d, count=20)
        self.assertEqual(set(report["program_completion"]["completion_samples"]), {NOW + 10})
        d["observations"] = [observation("short", 5)]
        unknown = self.forecast(p, d, count=20)
        self.assertEqual(unknown["program_completion"]["unknown_samples"], 20)
        d["residuals"] = [{"operation_id": "work", "elapsed_s": 7, "observed_at": NOW + 7,
                           "source_sha256": SOURCE, "samples_s": [6], "evidence_ref": "remaining-work-assessment"}]
        residual = self.forecast(p, d, count=20)
        self.assertEqual(set(residual["program_completion"]["completion_samples"]), {NOW + 13})
        d["residuals"][0]["source_sha256"] = "b" * 64
        stale = self.forecast(p, d, count=20)
        self.assertEqual(stale["status"], "unknown")
        self.assertTrue(any(row["reason"] == "stale_residual:work" for row in stale["scenario_issues"]))

    def test_forecast_never_selects_a_mode_using_realized_future_duration(self):
        p = problem()
        other = deepcopy(p["operations"][0]["modes"][0])
        other.update(id="alternative", estimate_key="other", duration_s=5)
        p["operations"][0]["modes"].append(other)
        d = data()
        d["scenarios"] = [{"estimate_key": "work", "samples_s": [20], "evidence_ref": "slow-realization"},
                          {"estimate_key": "other", "samples_s": [1], "evidence_ref": "fast-realization"}]
        report = self.forecast(p, d, count=20)
        self.assertEqual(set(report["program_completion"]["completion_samples"]), {NOW + 20})
        self.assertEqual(report["settings"]["simulation_policy"], "sgs_replay")

    def test_forecast_replays_priority_without_future_path_hindsight(self):
        p = problem([operation("A", duration=10), operation("B", duration=1),
                     operation("C", duration=10, resource="reviewer", predecessors=[("B", "check_pass")])])
        p["resources"][0]["capacity"] = 1
        d = data()
        d["scenarios"] = [{"estimate_key": key, "samples_s": [duration], "evidence_ref": "realization"}
                          for key, duration in (("A", 100), ("B", 1), ("C", 1))]
        report = self.forecast(p, d, count=20)
        # Original B->C path wins priority. Sampling must not reverse it to A.
        self.assertEqual(set(report["program_completion"]["completion_samples"]), {NOW + 101})

    def test_future_duration_observations_are_explicitly_excluded(self):
        d = data()
        row = observation("not-yet-observed", 1)
        row["observed_at"] = NOW + 1
        d["observations"] = [row]
        report = self.forecast(d=d, count=20)
        self.assertEqual(set(report["program_completion"]["completion_samples"]), {NOW + 4})
        self.assertEqual(report["excluded_observations"], [{"id": "not-yet-observed", "reason": "future_observation"}])

    def test_low_data_and_caller_calibrated_flag_do_not_support_commitment(self):
        p, d = problem(), data()
        d["calibrated"] = True
        d["calibration_records"] = history(2)
        report = self.forecast(p, d)
        decision = assess_commitment(p, build_schedule(p), report, "order", NOW + 100, min_probability=0.9)
        self.assertFalse(decision["supported"])
        self.assertEqual(report["calibration"]["status"], "uncalibrated")
        self.assertIn("insufficient_held_out_calibration_for_risk_rule", decision["reasons"])
        for flag in ("permission_granted", "commitment_authorized", "program_completion_authorized"):
            self.assertFalse(decision[flag])

    def test_held_out_coverage_supports_eligibility_but_never_authorizes(self):
        p, d = commitment_problem(), data()
        d["calibration_records"] = history(families=["verify", "release"])
        report = self.forecast(p, d)
        coverage = report["calibration"]["orders"]["order"]["quantile_coverage"]
        self.assertEqual(coverage["0.9"]["covered_count"], 30)
        self.assertAlmostEqual(coverage["0.9"]["coverage_lower_bound"], 0.05 ** (1 / 30))
        self.assertFalse(coverage["0.5"]["supported"])
        self.assertFalse(coverage["0.95"]["supported"])
        decision = assess_commitment(p, build_schedule(p), report, "order", NOW + 100, min_probability=0.9)
        self.assertTrue(decision["supported"], decision)
        self.assertEqual(decision["calibrated_probability_level"], 0.9)
        self.assertTrue(decision["authorization_required"])
        self.assertFalse(decision["commitment_authorized"])
        impossible = assess_commitment(p, build_schedule(p), report, "order", NOW + 1, min_probability=0.9)
        self.assertFalse(impossible["supported"])

    def test_commitment_requires_causal_terminal_release_acceptance(self):
        p, d = problem(), data()
        d["calibration_records"] = history()
        report = self.forecast(p, d)
        decision = assess_commitment(p, build_schedule(p), report, "order", NOW + 100, min_probability=0.9)
        self.assertEqual(report["calibration"]["status"], "supported")
        self.assertFalse(report["delivery_scope_complete"])
        self.assertFalse(decision["supported"])
        self.assertIn("unmodeled_order_acceptance:missing_acceptance_operation", decision["reasons"])
        p = commitment_problem()
        p["operations"][1]["depends_on"] = []
        d["calibration_records"] = history(families=["verify", "release"])
        report = self.forecast(p, d)
        decision = assess_commitment(p, build_schedule(p), report, "order", NOW + 100, min_probability=0.9)
        self.assertFalse(decision["supported"])
        self.assertIn("unmodeled_order_acceptance:acceptance_operation_does_not_follow_all_remaining_work", decision["reasons"])

    def test_calibration_rejects_version_scope_source_and_temporal_leakage(self):
        changes = {"source": lambda row: row.update(outcome_source_sha256="b" * 64),
                   "scope": lambda row: row.update(outcome_scope_version="changed"),
                   "model": lambda row: row.update(model_version="other-model"),
                   "data": lambda row: row.update(data_version="other-data"),
                   "policy": lambda row: row.update(policy_snapshot="old-policy"),
                   "cohort": lambda row: row.update(task_families=["different-task"]),
                   "outcome_leakage": lambda row: row.update(training_observation_ids=[row["outcome_id"]]),
                   "future_training": lambda row: row.update(training_cutoff_at=row["issued_at"] + 1),
                   "post_outcome": lambda row: row.update(issued_at=row["actual_completion_at"]),
                   "future_outcome": lambda row: row.update(observed_at=NOW + 1)}
        p, plan = problem(), build_schedule(problem())
        for name, change in changes.items():
            with self.subTest(name=name):
                d = data()
                d["calibration_records"] = history()
                for row in d["calibration_records"]:
                    change(row)
                report = self.forecast(p, d, count=30)
                decision = assess_commitment(p, plan, report, "order", NOW + 100, min_probability=0.9)
                self.assertFalse(decision["supported"])

    def test_incomplete_historical_outcomes_are_not_dropped_from_coverage(self):
        d = data()
        d["calibration_records"] = history()
        for row in d["calibration_records"][:20]:
            row.update(outcome="censored", actual_completion_at=None, observed_at=NOW - 1)
        report = self.forecast(d=d, count=20)
        coverage = report["calibration"]["orders"]["order"]["quantile_coverage"]["0.9"]
        self.assertEqual(coverage["sample_count"], 30)
        self.assertEqual(coverage["covered_count"], 10)
        self.assertEqual(report["calibration"]["status"], "uncalibrated")

    def test_duplicate_outcomes_do_not_inflate_sample_count(self):
        d = data()
        d["calibration_records"] = history()
        for row in d["calibration_records"]:
            row["outcome_id"] = "one-observed-delivery"
        report = self.forecast(d=d, count=20)
        self.assertEqual(report["calibration"]["orders"]["order"]["quantile_coverage"]["0.9"]["sample_count"], 1)
        self.assertEqual(len(report["calibration"]["rejected_records"]), 29)

    def test_binding_changes_and_forged_calibration_fail_closed(self):
        p, d = problem(), data()
        d["calibration_records"] = history()
        report, plan = self.forecast(p, d), build_schedule(p)
        p["orders"][0]["source_sha256"] = "b" * 64
        stale = assess_commitment(p, plan, report, "order", NOW + 100, min_probability=0.9)
        self.assertFalse(stale["supported"])
        self.assertIn("stale_forecast_binding", stale["reasons"])
        p, d = problem(), data()
        forged = self.forecast(p, d)
        forged["calibration"]["orders"]["order"]["supported_probability_levels"] = [0.9]
        forged["calibration"]["status"] = "supported"
        forged["forecast_digest"] = forecast_report_digest(forged)
        forged["id"] = "forecast-" + forged["forecast_digest"]
        result = assess_commitment(p, build_schedule(p), forged, "order", NOW + 100, min_probability=0.9)
        self.assertFalse(result["supported"])
        self.assertIn("calibration_evidence_mismatch", result["reasons"])
        forged = self.forecast(p, d)
        forged["source_bindings"]["order"]["source_sha256"] = "b" * 64
        forged["forecast_digest"] = forecast_report_digest(forged)
        forged["id"] = "forecast-" + forged["forecast_digest"]
        result = assess_commitment(p, build_schedule(p), forged, "order", NOW + 100, min_probability=0.9)
        self.assertIn("stale_forecast_metadata", result["reasons"])

    def test_reproducible_complete_input_binding_and_no_mutation(self):
        p, d = problem(), data()
        before = deepcopy((p, d))
        a, b = self.forecast(p, d, count=20), self.forecast(p, d, count=20)
        self.assertEqual(a, b)
        self.assertEqual((p, d), before)
        self.assertEqual(a["forecast_digest"], forecast_report_digest(a))
        p["resources"][0]["capacity"] = 1
        self.assertNotEqual(self.forecast(p, d, count=20)["input_digest"], a["input_digest"])

    def test_repository_example_stays_conditional_and_uncalibrated(self):
        root = Path(__file__).resolve().parents[1]
        p = json.loads((root / "examples" / "production-plan.json").read_text())
        d = json.loads((root / "examples" / "production-forecast-data.json").read_text())
        report = self.forecast(p, d, count=20)
        self.assertEqual(report["status"], "conditional")
        self.assertEqual(report["calibration"]["status"], "uncalibrated")
        self.assertFalse(report["program_completion_authorized"])


if __name__ == "__main__":
    unittest.main()
