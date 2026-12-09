import json
from pathlib import Path
import shutil
import tempfile
import unittest

from devgov.core import Registry, canonical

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

    def test_stale_dependency_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            shutil.copytree(ROOT/"governance",root/"governance")
            path=root/"governance/records/POL-001.json"
            row=json.loads(path.read_text())
            row["depends_on"]=["ADR-001"]
            path.write_text(json.dumps(row))
            with self.assertRaisesRegex(ValueError,"stale dependency"):
                Registry(root)

    def test_cycle_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            shutil.copytree(ROOT/"governance",root/"governance")
            path=root/"governance/records/ADR-002.json"
            row=json.loads(path.read_text())
            row["depends_on"]=["POL-001"]
            path.write_text(json.dumps(row))
            with self.assertRaisesRegex(ValueError,"cycle"):
                Registry(root)
