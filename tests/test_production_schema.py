"""Structural schema, full-scope coverage and source-bound snapshot validation."""
from copy import deepcopy
import unittest

from devgov.production_schema import canonical_json, event_is_current, problem_digest, validate_problem
from test_scheduling import edge, mode, operation, problem, resource


class ProductionSchemaTests(unittest.TestCase):
    def test_normalization_is_isolated_canonical_and_extension_bound(self):
        original = problem()
        normalized = validate_problem(original)
        normalized["operations"][0]["modes"][0]["duration_s"] = 10
        self.assertEqual(original["operations"][0]["modes"][0]["duration_s"], 1)
        p = problem([operation("b"), operation("a")])
        reversed_input = deepcopy(p)
        reversed_input["operations"].reverse()
        self.assertEqual(problem_digest(p), problem_digest(reversed_input))
        reversed_input["host_observation"] = "new"
        self.assertNotEqual(problem_digest(p), problem_digest(reversed_input))

    def test_required_obligation_needs_operation_or_explicit_package(self):
        p = problem()
        p["orders"][0]["required_ids"].append("missing")
        with self.assertRaisesRegex(ValueError, "uncovered required obligations"):
            validate_problem(p)

    def test_cycle_wrong_event_and_cross_scope_operations_are_rejected(self):
        p = problem([operation("a", depends_on=[edge("b")]), operation("b", depends_on=[edge("a")])])
        with self.assertRaisesRegex(ValueError, "cycle"):
            validate_problem(p)
        p = problem([operation("a"), operation("b", depends_on=[edge("a", "independent_acceptance")])])
        with self.assertRaisesRegex(ValueError, "cannot emit"):
            validate_problem(p)
        p = problem()
        p["operations"][0]["requirement_ids"] = ["unauthorized"]
        with self.assertRaisesRegex(ValueError, "outside authorized"):
            validate_problem(p)

    def test_boolean_nan_unknown_duration_and_calendar_contract(self):
        for value in (0, -1, True):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    validate_problem(problem([operation("bad", value)]))
        self.assertIsNone(validate_problem(problem([operation("unknown", None)]))["operations"][0]["modes"][0]["duration_s"])
        with self.assertRaises(ValueError):
            canonical_json({"not_finite": float("nan")})
        p = problem(resources=[resource(calendar=[{"start": 1, "end": 3, "capacity": 0}, {"start": 2, "end": 4, "capacity": 1}])])
        with self.assertRaisesRegex(ValueError, "overlap"):
            validate_problem(p)

    def test_writes_require_exclusive_declared_checkout(self):
        p = problem([operation("writer", modes=[mode(writes=True, workspace_resource="worker")])])
        validate_problem(p)
        p["resources"][0]["capacity"] = 2
        with self.assertRaisesRegex(ValueError, "exclusive"):
            validate_problem(p)

    def test_artifact_lineage_preserves_causality_but_cannot_carry_acceptance(self):
        event = {"source_sha256": "a" * 64, "evidence_ref": "original", "observed_at": 0,
                 "carried_to_source_sha256": "c" * 64, "carried_scope_version": "scope-v1", "source_transition_ref": "second-write",
                 "source_transitions": [{"from_source_sha256": "a" * 64, "source_sha256": "b" * 64, "scope_version": "scope-v1", "attempt_id": "first-write", "evidence_ref": "writer1", "observed_at": 1},
                                        {"from_source_sha256": "b" * 64, "source_sha256": "c" * 64, "scope_version": "scope-v1", "attempt_id": "second-write", "evidence_ref": "writer2", "observed_at": 2}]}
        p = problem([operation("historic", state="done", events={"artifact_ready": event})], now=3)
        p["policy"]["freeze_until"] = 3
        p["orders"][0]["source_sha256"] = "c" * 64
        normalized = validate_problem(p)
        self.assertTrue(event_is_current(normalized, normalized["operations"][0], "artifact_ready"))
        self.assertFalse(event_is_current(normalized, normalized["operations"][0], "artifact_ready", at=1))
        self.assertEqual(normalized["operations"][0]["events"]["artifact_ready"]["source_sha256"], "a" * 64)
        broken = deepcopy(p)
        broken["operations"][0]["events"]["artifact_ready"]["source_transitions"][1]["from_source_sha256"] = "d" * 64
        with self.assertRaisesRegex(ValueError, "not contiguous"):
            validate_problem(broken)
        acceptance = deepcopy(p)
        acceptance["operations"][0].update(phase="review", produces=["independent_acceptance"], events={"independent_acceptance": event})
        with self.assertRaisesRegex(ValueError, "only artifact"):
            validate_problem(acceptance)

    def test_duplicate_ids_and_replay_unknown_modes_are_invalid(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            validate_problem(problem([operation("same"), operation("same")]))
        p = problem()
        p["policy"]["replay"] = {"order": ["work"], "modes": {"work": "missing"}}
        with self.assertRaisesRegex(ValueError, "unknown"):
            validate_problem(p)


if __name__ == "__main__":
    unittest.main()
