"""Continuation must retain executable work or a future wakeup for every gap."""
from copy import deepcopy
from pathlib import Path
import unittest

from devgov.core import Registry
from devgov.continuity import reconcile


ROOT = Path(__file__).resolve().parents[1]
NOW = "2026-12-10T00:00:00Z"
REVISION = "continuation-candidate"


class ContinuationActionsTests(unittest.TestCase):
    def setUp(self):
        self.registry = Registry(ROOT)
        self.target = self.registry.continuity["targets"]["product"]
        self.state = {
            "schema_version": 1,
            "target_id": "product",
            "snapshot": self.registry.snapshot,
            "revision": REVISION,
            "implementers": ["worker-a"],
            "items": {},
            "audits": {},
            "findings": [],
        }
        for row in self.registry.continuity["obligations"]:
            self.state["items"][row["id"]] = {
                "state": "accepted",
                "receipts": [
                    {
                        "id": criterion["id"],
                        "status": "pass",
                        "reviewer": "reviewer-b",
                        "evidence_ref": "fixture-receipt",
                    }
                    for criterion in row["criteria"]
                ],
            }
        for key in self.target["audit_ids"]:
            self.state["audits"][key] = {
                "status": "pass",
                "reviewer": "reviewer-b",
                "evidence_ref": "fixture-audit",
                "coverage_ref": "fixture-coverage",
                "unassessed_scope": [],
            }

    def report(self, now=NOW):
        return reconcile(
            self.registry, "product", self.state["revision"], now, self.state
        )

    def action(self, report, kind, identifier):
        matches = [
            item for item in report["candidate_actions"]
            if item["kind"] == kind and item["id"] == identifier
        ]
        self.assertEqual(len(matches), 1, (kind, identifier, report))
        return matches[0]

    def finding(self, identifier="F-1", severity="blocking"):
        return {
            "id": identifier,
            "severity": severity,
            "disposition": "open",
            "description": "Recovery workflow remains incomplete",
            "owner": "worker",
        }

    def test_missing_audit_remains_actionable_after_implementation_finishes(self):
        audit_id = self.target["audit_ids"][0]
        del self.state["audits"][audit_id]
        result = self.report()
        candidate = self.action(result, "audit", audit_id)
        self.assertEqual(candidate["action"], "perform_audit")
        self.assertEqual(candidate["owner"], "independent_reviewer")
        self.assertEqual(candidate["layer"], "L4")
        self.assertTrue(candidate["blocking"])
        self.assertEqual(result["status"], "action_required")

    def test_audit_waits_for_required_capabilities_instead_of_accepting_coverage(self):
        self.state["audits"] = {}
        self.state["items"]["OBL-001"] = {"state": "open"}
        result = self.report()
        self.assertTrue(result["missing_audits"])
        self.assertFalse(any(c["kind"] == "audit" for c in result["candidate_actions"]))
        self.action(result, "obligation", "OBL-001")

    def test_unresolved_findings_always_produce_disposition_work(self):
        for severity in ("blocking", "unknown", "nonblocking"):
            with self.subTest(severity=severity):
                self.state["findings"] = [self.finding(severity=severity)]
                result = self.report()
                candidate = self.action(result, "finding", "F-1")
                self.assertEqual(candidate["action"], "register_or_reconcile_finding")
                self.assertTrue(candidate["blocking"])
                self.assertEqual(result["status"], "action_required")

    def test_active_lease_returns_waiting_and_normalized_wakeup(self):
        self.state["items"]["OBL-001"] = {
            "state": "running", "lease_until": "2026-12-10T12:00:00+09:00"
        }
        result = self.report()
        self.assertEqual(result["status"], "waiting")
        self.assertEqual(result["candidate_actions"], [])
        self.assertEqual(result["next_wakeup_at"], "2026-12-10T03:00:00+00:00")
        wakeups = [
            entry for entry in result["review_schedule"]
            if entry["kind"] == "obligation" and entry["id"] == "OBL-001"
        ]
        self.assertEqual(len(wakeups), 1)
        self.assertEqual(wakeups[0]["at"], result["next_wakeup_at"])

    def test_lease_expiry_resumes_recovery_at_the_deadline(self):
        self.state["items"]["OBL-001"] = {
            "state": "queued", "lease_until": NOW
        }
        result = self.report()
        candidate = self.action(result, "obligation", "OBL-001")
        self.assertEqual(candidate["action"], "recover_stale_lease")
        self.assertEqual(result["status"], "action_required")

    def test_valid_future_deferral_cannot_hide_a_required_obligation(self):
        self.state["items"]["OBL-001"] = {
            "state": "deferred",
            "reviewer": "reviewer-b",
            "evidence_ref": "fixture",
            "waiver_ref": "claimed-waiver",
            "next_review_at": "2027-01-01T00:00:00Z",
        }
        result = self.report()
        candidate = self.action(result, "obligation", "OBL-001")
        self.assertEqual(candidate["action"], "required_item_cannot_be_deferred")
        self.assertEqual(result["status"], "action_required")

    def test_optional_deferral_expiry_restores_disposition_work(self):
        optional_id = self.target["optional_ids"][0]
        self.state["items"][optional_id] = {
            "state": "deferred",
            "reviewer": "reviewer-b",
            "evidence_ref": "fixture",
            "waiver_ref": "claimed-waiver",
            "next_review_at": "2026-12-10T01:00:00Z",
        }
        before = self.report()
        self.assertEqual(before["status"], "structurally_ready_for_trusted_review")
        self.assertEqual(before["next_wakeup_at"], "2026-12-10T01:00:00+00:00")
        after = self.report("2026-12-10T01:00:00Z")
        candidate = self.action(after, "obligation", optional_id)
        self.assertEqual(candidate["action"], "reconsider_deferral")
        self.assertEqual(after["status"], "action_required")

    def test_global_candidate_cap_prioritizes_gaps_before_optional_work(self):
        self.state["audits"] = {}
        self.state["findings"] = [
            self.finding("F-blocking"), self.finding("F-unknown", "unknown")
        ]
        optional_id = self.target["optional_ids"][0]
        self.state["items"][optional_id] = {"state": "open"}
        result = self.report()
        limit = self.registry.project["budgets"]["max_reconcile_candidates"]
        candidates = result["candidate_actions"]
        self.assertEqual(len(candidates), limit)
        self.assertEqual(candidates[0]["kind"], "finding")
        self.assertEqual(candidates[0]["id"], "F-unknown")
        self.assertTrue(all(candidate["blocking"] for candidate in candidates))
        self.assertFalse(any(c["kind"] == "obligation" and c["id"] == optional_id for c in candidates))
        total = len(self.target["audit_ids"]) + len(self.state["findings"]) + 1
        self.assertEqual(result["remaining_candidate_count"], total - limit)

    def test_action_identity_survives_rescan_but_changes_with_revision_or_policy(self):
        self.state["findings"] = [self.finding()]
        first = self.action(self.report(), "finding", "F-1")["action_id"]
        later = self.action(self.report("2026-12-10T02:00:00Z"), "finding", "F-1")["action_id"]
        self.assertTrue(isinstance(first, str) and first)
        self.assertEqual(first, later)
        self.state["revision"] = "another-candidate"
        revised = self.action(self.report(), "finding", "F-1")["action_id"]
        self.assertNotEqual(first, revised)
        self.registry.snapshot = "another-policy-snapshot"
        self.state["snapshot"] = self.registry.snapshot
        policy_changed = self.action(self.report(), "finding", "F-1")["action_id"]
        self.assertNotEqual(revised, policy_changed)

    def test_action_kinds_prevent_identifier_collisions(self):
        audit_id = self.target["audit_ids"][0]
        del self.state["audits"][audit_id]
        self.state["findings"] = [self.finding(audit_id)]
        result = self.report()
        finding = self.action(result, "finding", audit_id)
        audit = self.action(result, "audit", audit_id)
        self.assertNotEqual(finding["action_id"], audit["action_id"])

    def test_continuation_proposals_neither_mutate_observations_nor_grant_authority(self):
        self.state["findings"] = [self.finding()]
        self.state["audits"] = {}
        before = deepcopy(self.state)
        result = self.report()
        self.assertTrue(result["candidate_actions"])
        self.assertEqual(before, self.state)
        for flag in ("program_completion_authorized", "dispatch_authorized", "evidence_authenticated"):
            self.assertIs(result[flag], False)


if __name__ == "__main__":
    unittest.main()
