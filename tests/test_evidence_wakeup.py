"""Authenticated evidence deadlines survive completion and controller restart."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from devgov.continuity import observation_digest
from devgov.core import Registry
from devgov.host import LocalHost, completion_context_sha256, later
from devgov.policy import EvidenceAuthority, PolicyEngine


ROOT = Path(__file__).resolve().parents[1]
NOW = "2026-12-10T00:00:00+00:00"
SOURCE = "a" * 64
COMPLETION_CONTEXTS = {"product": {"stage": "local", "profile": "standard",
                                    "paths": ["src/app.py"], "record_ids": ["CON-001"]}}


class EvidenceWakeupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.registry = Registry(ROOT)
        self.registry.continuity = deepcopy(self.registry.continuity)
        self.registry.continuity["obligations"] = self.registry.continuity["obligations"][:2]
        self.registry.continuity["audits"] = self.registry.continuity["audits"][:1]
        self.registry.continuity["targets"] = {"product": {
            "required_ids": ["OBL-001"], "optional_ids": ["OBL-002"], "audit_ids": ["AUD-001"]}}
        self.authority = EvidenceAuthority.create(self.base / "trust", "wakeup-fixture", {
            "worker": {"roles": ["worker"]}, "reviewer": {"roles": ["independent_reviewer"]},
            "release": {"roles": ["release_authority"]}, "planner": {"roles": ["governance_owner"]}})
        policy = {"schema_version": 1, "project_id": "wakeup-fixture", "snapshot": self.registry.snapshot,
                  "grants": [{"actor": actor, "actions": [action], "targets": ["product"],
                              "paths": ["*"], "record_ids": ["*"], "stages": ["local"], "profiles": ["standard"]}
                             for actor, action in (("worker", "execute"), ("reviewer", "review"),
                                                   ("release", "release"), ("planner", "waive"))],
                  "profiles": {"standard": {"allow_deferred": ["technical_debt"]}},
                  "protected_paths": [], "required_gates": {"local": []}, "nonwaivable": [],
                  "debt_budget": {"max_open": 1, "max_risk": 1}}
        self.engine = PolicyEngine(policy, self.authority)
        self.host = self.open_host()
        self.addCleanup(lambda: self.host.close())
        self.host.initialize("product", "candidate-1", ["worker"], NOW)

    def open_host(self):
        return LocalHost(self.registry, self.base / "host.sqlite", self.authority.verify_receipt,
                         authorize_action=self.engine.evaluate_host_action,
                         authorize_deferral=self.engine.evaluate, project_id="wakeup-fixture",
                         source_observer=lambda: SOURCE, completion_contexts=COMPLETION_CONTEXTS)

    def signed(self, kind, subject, observation=None, ttl=300, actor="reviewer", **extra):
        payload = {"target_id": "product", "revision": "candidate-1", "snapshot": self.registry.snapshot,
                   "source_sha256": SOURCE, "kind": kind, "id": subject, **extra}
        if observation is not None:
            payload["observation"] = observation
        if kind == "completion":
            payload.setdefault("completion_context_sha256", completion_context_sha256(COMPLETION_CONTEXTS["product"]))
        return self.authority.sign(actor, payload, NOW, ttl_s=ttl)

    def ready(self, short_kind=None):
        for row in self.registry.continuity["obligations"]:
            observation = {"state": "accepted", "receipts": [
                {"id": c["id"], "status": "pass", "evidence_ref": "fixture:criterion-result"}
                for c in row["criteria"]]}
            ttl = 10 if short_kind == "obligation" and row["id"] == "OBL-001" else 300
            self.host.ingest("product", self.signed("obligation", row["id"], observation, ttl), NOW)
        self.host.ingest("product", self.signed("audit", "AUD-001", {
            "status": "pass", "evidence_ref": "fixture:audit-result", "coverage_ref": "fixture:coverage",
            "unassessed_scope": []}, 10 if short_kind == "audit" else 300), NOW)

    def complete(self, ttl=300):
        return self.host.ingest("product", self.signed("completion", "product", ttl=ttl, actor="release",
            observation_digest=observation_digest(self.host.observations("product"))), NOW)

    def assert_wakeup_and_reopen(self, completed, seconds=10):
        self.assertTrue(completed["program_completion_authorized"])
        self.assertEqual(completed["next_wakeup_at"], later(NOW, seconds))
        reopened = self.host.status("product", later(NOW, seconds))
        self.assertFalse(reopened["program_completion_authorized"])
        return reopened

    def test_accepted_obligation_expiry_survives_restart_as_a_wakeup(self):
        self.ready("obligation")
        self.complete()
        self.host.close()
        self.host = self.open_host()
        reopened = self.assert_wakeup_and_reopen(self.host.status("product", NOW))
        self.assertEqual(reopened["structural"]["required_claims_structurally_complete"], 0)

    def test_audit_expiry_schedules_reassessment_of_completed_target(self):
        self.ready("audit")
        reopened = self.assert_wakeup_and_reopen(self.complete())
        self.assertEqual(reopened["structural"]["missing_audits"], ["AUD-001"])

    def test_completion_expiry_schedules_another_release_decision(self):
        self.ready()
        reopened = self.assert_wakeup_and_reopen(self.complete(ttl=10))
        self.assertIn("completion", [work["phase"] for work in reopened["dispatchable"]])

    def test_resolved_finding_expiry_schedules_reconsideration(self):
        self.ready()
        self.host.add_finding("product", {"id": "F-review", "severity": "blocking",
            "description": "A reviewed issue", "owner": "worker"}, "reviewer", NOW)
        self.host.ingest("product", self.signed("finding", "F-review", {
            "disposition": "resolved", "evidence_ref": "fixture:resolved-result"}, ttl=10), NOW)
        reopened = self.assert_wakeup_and_reopen(self.complete())
        self.assertEqual([finding["id"] for finding in reopened["structural"]["unresolved_findings"]], ["F-review"])

    def test_tampered_receipt_deadline_is_excluded_from_wakeups(self):
        self.ready()
        self.complete()
        record = self.host.db.execute("SELECT envelope FROM receipts WHERE kind='audit'").fetchone()
        envelope = json.loads(record["envelope"])
        envelope["expires_at"] = later(NOW, 5)
        self.host.db.execute("UPDATE receipts SET envelope=? WHERE kind='audit'", (json.dumps(envelope),))
        report = self.host.sync("product", NOW)
        self.assertFalse(report["program_completion_authorized"])
        self.assertEqual(report["next_wakeup_at"], later(NOW, 300))
        self.assertEqual(report["structural"]["missing_audits"], ["AUD-001"])

    def test_revoked_receipts_do_not_keep_their_old_deadlines(self):
        self.ready()
        self.complete(ttl=10)
        path = self.authority.root / "trust.json"
        config = json.loads(path.read_text())
        config["principals"]["reviewer"]["active"] = False
        path.write_text(json.dumps(config))
        report = self.host.sync("product", NOW)
        self.assertFalse(report["program_completion_authorized"])
        self.assertIsNone(report["next_wakeup_at"])

    def test_waiver_policy_deadline_precedes_later_receipt_expiry(self):
        self.ready()
        self.engine.policy["grants"][-1]["expires_at"] = later(NOW, 15)
        obligation = self.registry.continuity["obligations"][1]
        waiver = self.signed("waiver", "W-optional", actor="planner",
            subject_kind="obligation", subject_id=obligation["id"], scope=obligation.get("paths", []),
            record_ids=obligation["record_ids"], profile="standard", target_stage="local",
            category="technical_debt", risk=1, reason="Bounded optional work", owner="worker",
            expires_at=later(NOW, 60), exit_condition="Independent review of implementation",
            evidence_ref="fixture:waiver-assessment")
        self.host.ingest("product", self.signed("obligation", obligation["id"], {
            "state": "deferred", "evidence_ref": "fixture:deferral-review", "waiver_ref": "W-optional",
            "waiver": waiver, "next_review_at": later(NOW, 60)}), NOW)
        reopened = self.assert_wakeup_and_reopen(self.complete(), seconds=15)
        self.assertEqual(reopened["active_debt"]["count"], 0)


if __name__ == "__main__":
    unittest.main()
