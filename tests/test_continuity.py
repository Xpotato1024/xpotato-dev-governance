from pathlib import Path
import unittest

from devgov.core import Registry
from devgov.continuity import reconcile

ROOT=Path(__file__).resolve().parents[1]
NOW="2026-12-09T12:00:00Z"
REV="candidate-1"


class ContinuityTests(unittest.TestCase):
    def setUp(self):
        self.r=Registry(ROOT)
        self.target=self.r.continuity["targets"]["product"]
        self.state={"schema_version":1,"target_id":"product","snapshot":self.r.snapshot,
                    "revision":REV,"implementers":["worker-a"],"items":{},"audits":{},"findings":[]}

    def run_state(self):
        return reconcile(self.r,"product",REV,NOW,self.state)

    def fill_claims(self):
        for row in self.r.continuity["obligations"]:
            self.state["items"][row["id"]]={"state":"accepted","receipts":[
                {"id":c["id"],"status":"pass","reviewer":"reviewer-b","evidence_ref":"fixture"}
                for c in row["criteria"]]}
        for key in self.target["audit_ids"]:
            self.state["audits"][key]={"status":"pass","reviewer":"reviewer-b","evidence_ref":"fixture",
                                       "coverage_ref":"fixture-coverage","unassessed_scope":[]}

    def test_empty_observations_do_not_complete(self):
        result=self.run_state()
        self.assertEqual(result["required_claims_structurally_complete"],0)
        self.assertEqual(len(result["required_blockers"]),len(self.target["required_ids"]))
        self.assertFalse(result["program_completion_authorized"])
        self.assertEqual(result["status"],"action_required")

    def test_clean_room_pass_cannot_replace_missing_capability(self):
        self.fill_claims()
        del self.state["items"]["OBL-002"]
        result=self.run_state()
        self.assertEqual(result["missing_audits"],[])
        self.assertIn("OBL-002",[x["id"] for x in result["required_blockers"]])
        self.assertEqual(result["status"],"action_required")

    def test_incomplete_product_audit_blocks(self):
        self.fill_claims()
        self.state["audits"]["AUD-003"]["unassessed_scope"]=["upgrade"]
        self.assertIn("AUD-003",self.run_state()["missing_audits"])

    def test_undisposed_discovery_blocks_even_if_all_claims_pass(self):
        self.fill_claims()
        self.state["findings"]=[{"id":"F-1","severity":"unknown","disposition":"open",
                                  "description":"missing real integration","owner":"orchestrator"}]
        self.assertEqual(self.run_state()["status"],"action_required")

    def test_accepted_label_is_not_evidence(self):
        self.state["items"]["OBL-001"]={"state":"accepted","receipts":[]}
        self.assertEqual(self.run_state()["required_claims_structurally_complete"],0)

    def test_self_review_not_counted(self):
        self.fill_claims()
        self.state["items"]["OBL-001"]["receipts"][0]["reviewer"]="worker-a"
        self.assertEqual(self.run_state()["required_claims_structurally_complete"],0)

    def test_required_deferral_not_completion(self):
        self.fill_claims()
        self.state["items"]["OBL-001"]={"state":"deferred","waiver_ref":"x","evidence_ref":"x",
                                        "reviewer":"reviewer-b","next_review_at":"2026-12-10T00:00:00Z"}
        self.assertEqual(self.run_state()["status"],"action_required")

    def test_expired_lease_reconsidered(self):
        self.state["items"]["OBL-001"]={"state":"running","lease_until":"2026-12-08T00:00:00Z"}
        self.assertEqual(self.run_state()["candidate_actions"][0]["action"],"recover_stale_lease")

    def test_stale_revision_rejected(self):
        self.state["revision"]="old"
        with self.assertRaisesRegex(ValueError,"stale"):
            self.run_state()

    def test_ready_claims_never_authorize_completion(self):
        self.fill_claims()
        result=self.run_state()
        self.assertEqual(result["status"],"structurally_ready_for_trusted_review")
        self.assertFalse(result["program_completion_authorized"])
        self.assertFalse(result["evidence_authenticated"])
        self.assertFalse(result["dispatch_authorized"])

    def test_optional_unrecorded_work_does_not_silently_disappear(self):
        self.fill_claims()
        del self.state["items"]["OBL-010"]
        self.assertEqual(self.run_state()["status"],"action_required")
        self.state["items"]["OBL-010"]={"state":"rejected","reviewer":"reviewer-b",
                                         "evidence_ref":"fixture","decision_ref":"low expected value"}
        self.assertEqual(self.run_state()["status"],"structurally_ready_for_trusted_review")
