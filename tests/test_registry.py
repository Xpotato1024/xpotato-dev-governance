import json
from pathlib import Path
import shutil
import tempfile
import unittest

from devgov.core import Registry, canonical
from devgov.context import retrieve_chunk

ROOT=Path(__file__).resolve().parents[1]

class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.r=Registry(ROOT)

    def test_context_is_deterministic_and_excludes_history(self):
        a=self.r.context(["devgov/core.py"],[])
        b=self.r.context(["devgov/core.py"],[])
        self.assertEqual(canonical(a),canonical(b))
        self.assertNotIn("ADR-001",[x["id"] for x in a["records"]])
        self.assertIn("POL-002",[x["id"] for x in a["records"]])

    def test_context_resolves_only_selected_references(self):
        packet=self.r.context(["devgov/core.py"],[])
        self.assertNotIn("framework",packet)
        self.assertIn("framework#/routing",packet["resolved_refs"])
        self.assertNotIn("framework#/model_profiles",packet["resolved_refs"])
        direct=self.r.record("POL-005")
        self.assertIn("framework#/model_profiles",direct["resolved_refs"])

    def test_model_classes_are_not_authority(self):
        t1=self.r.model_candidates("worker","T1")
        self.assertIn("gemini-4-neon",t1["candidate_ids"])
        self.assertNotIn("gemini-4-carbon",t1["candidate_ids"])
        self.assertEqual(t1["qualified_ids"],[])
        self.assertFalse(t1["permission_granted"])
        self.assertIn("gemini-4-carbon",self.r.model_candidates("worker","T0")["candidate_ids"])

    def test_machine_roles_bypass_model(self):
        value=self.r.model_candidates("runner","D0")
        self.assertEqual(value["execution_kind"],"machine")
        self.assertEqual(value["candidate_ids"],[])
        with self.assertRaises(ValueError):
            self.r.model_candidates("runner","T1")

    def test_catalog_does_not_pollute_worker_context(self):
        packet=self.r.context(["devgov/core.py"],[])
        self.assertNotIn("framework#/model_catalog",packet["resolved_refs"])
        self.assertIn("framework#/model_catalog",self.r.record("POL-006")["resolved_refs"])

    def test_overflow_and_unknown_path(self):
        for paths,limit in [(["devgov/core.py"],10),(["unmapped.py"],32000)]:
            with self.assertRaises(ValueError):
                self.r.context(paths,[],limit)

    def test_impact(self):
        self.assertIn("CON-002",self.r.impact("POL-001"))

    def test_route_separates_detection_from_cause(self):
        route=self.r.route("L4","lint_violation",0)
        self.assertEqual(route["cause"],"L3A")
        self.assertTrue(route["auto_eligible"])
        self.assertFalse(route["permission_granted"])

    def test_ambiguous_cause_and_exhaustion(self):
        self.assertEqual(self.r.route("L4","test_failed",0)["action"],"investigate_without_mutation")
        n=self.r.project["budgets"]["max_same_fingerprint_attempts"]
        self.assertFalse(self.r.route("L4","lint_violation",n)["auto_eligible"])
        self.assertEqual(self.r.route("L4","undelegated_goal_decision",0)["owner"],"human")

    def test_protected_layers_not_auto(self):
        for signal in ["spec_conflict","gate_policy_conflict","oracle_defect","delivery_failure"]:
            self.assertFalse(self.r.route("L4",signal,0)["auto_eligible"])

    def test_plan_is_not_approval(self):
        p=self.r.plan("pr")
        self.assertFalse(p["executed"])
        self.assertFalse(p["overall_approval"])
        self.assertLessEqual(sum(c["timeout_s"] for c in p["checks"]),p["budget_s"])

    def test_invalid_dependencies(self):
        for key, dep, error in [("POL-001", "ADR-001", "stale dependency"), ("ADR-002", "POL-001", "cycle")]:
            with self.subTest(key=key), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                shutil.copytree(ROOT/"governance", root/"governance")
                path = root/"governance/records"/(key + ".json")
                path.write_bytes(canonical(dict(self.r.records[key], depends_on=[dep])))
                with self.assertRaisesRegex(ValueError, error):
                    Registry(root)

    def test_merge_then_retire_keeps_history_out_of_live_context(self):
        records = self.r.records
        records["prior"] = dict(records["ADR-001"], id="prior")
        merged = records["ADR-002"]
        merged.update(supersedes=["ADR-001", "prior"], rationale="Both describe the same choice")
        self.r.validate()
        self.assertNotIn("supersedes", retrieve_chunk(self.r, "record:ADR-002")["value"])
        for bad in ([], [None], ["missing"], ["prior", "prior"], ["ADR-001"], ["ADR-002"]):
            merged["supersedes"] = bad
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.r.validate()
        merged["supersedes"] = ["ADR-001", "prior"]
        records["obsolete"] = dict(records["prior"], id="obsolete", status="retired", rationale=" ")
        with self.assertRaisesRegex(ValueError, "rationale"):
            self.r.validate()
        records["obsolete"]["rationale"] = "Export format removed"
        self.r.validate()
        self.assertEqual(self.r.record("obsolete")["record"]["status"], "retired")
        self.assertNotIn("obsolete", [r["id"] for r in self.r.context(["devgov/core.py"], [])["records"]])
        with self.assertRaises(ValueError):
            retrieve_chunk(self.r, "record:obsolete")
        for key, reason in [("ADR-002", "stale dependency"), ("CON-006", "invalid coverage"),
                            ("CON-008", "unresolved record")]:
            row = records[key]
            row.update(status="retired", rationale="Cannot silently drop a live reference")
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, reason):
                self.r.validate()
            row["status"] = "active"
