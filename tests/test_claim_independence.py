"""Live claims recheck participant independence without relaxing signed scope."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest

from devgov.core import Registry
from devgov.host import LocalHost
from devgov.policy import EvidenceAuthority, PolicyEngine, digest
from devgov.project import initialize_project


NOW = "2026-12-10T00:00:00+00:00"
SOURCE = "a" * 64
PROJECT = "claim-independence-fixture"


class ClaimIndependenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / "candidate"
        initialize_project(self.root, PROJECT, "Implement the fixture", "The fixture works",
                           [sys.executable, "-c", "pass"])
        path = self.root / "governance/continuity.json"
        manifest = json.loads(path.read_text())
        second = deepcopy(manifest["obligations"][0])
        second.update(id="OBL-SECOND", priority=90)
        second["criteria"][0]["id"] = "AC-SECOND"
        manifest["obligations"].append(second)
        manifest["targets"]["product"]["required_ids"].append(second["id"])
        path.write_text(json.dumps(manifest))
        self.registry = Registry(self.root)
        self.authority = EvidenceAuthority.create(self.base / "trust", PROJECT, {
            "worker": {"roles": ["worker"]},
            "new-worker": {"roles": ["worker"]},
            "owner": {"roles": ["governance_owner", "orchestrator"]},
            "analyst": {"roles": ["orchestrator", "independent_reviewer"]},
        }, candidate_root=self.root)
        policy = {
            "schema_version": 1, "project_id": PROJECT, "snapshot": self.registry.snapshot,
            "grants": [{"actor": actor, "actions": actions, "targets": ["product"],
                        "paths": ["*"], "record_ids": ["*"]}
                       for actor, actions in (("worker", ["execute"]),
                                              ("new-worker", ["execute"]),
                                              ("owner", ["execute", "approve_protected_change"]),
                                              ("analyst", ["execute", "review"]))],
            "profiles": {"standard": {"allow_deferred": []}},
            "protected_paths": ["protected/*"], "required_gates": {"local": []},
            "nonwaivable": [], "debt_budget": {"max_open": 0, "max_risk": 0},
        }
        self.engine = PolicyEngine(policy, self.authority)
        self.host = LocalHost(self.registry, self.base / "host.sqlite", self.authority.verify_receipt,
                              authorize_action=self.engine.evaluate_host_action, project_id=PROJECT,
                              source_observer=lambda: SOURCE)
        self.addCleanup(self.host.close)
        self.host.initialize("product", "candidate-1", ["worker"], NOW)

    def pending(self, subject, phase="implement"):
        return next(work for work in self.host.sync("product", NOW)["dispatchable"]
                    if work["subject"] == subject and work["phase"] == phase)

    def queue_investigation(self):
        work = self.pending("OBL-SECOND")
        claim = self.host.claim("product", "worker", now=NOW, work_id=work["work_id"])
        self.host.finish(claim, {"status": "failed", "reason": "unexplained_failure"}, NOW)
        return self.pending("OBL-SECOND", "investigate")

    def protected_scope(self, work, actor):
        # Construct the exact approval request independently of the host helper.
        # An execution principal belongs to the participant set before dispatch.
        request = {
            "project_id": PROJECT, "target_id": "product", "revision": "candidate-1",
            "snapshot": self.registry.snapshot, "actor": actor, "action": "execute",
            "implementers": sorted(set(self.host.observations("product")["implementers"]) | {actor}),
            "paths": ["protected/settings.py"], "record_ids": ["REQ-PROJECT"],
            "profile": "standard", "stage": "local", "work_id": work["work_id"],
            "phase": work["phase"], "argv": [], "max_concurrency": 1, "source_sha256": SOURCE,
        }
        approval = self.authority.sign("owner", {
            "target_id": "product", "revision": "candidate-1", "snapshot": self.registry.snapshot,
            "kind": "authorization", "id": "APP-" + actor, "request_sha256": digest(request),
        }, NOW)
        return {"paths": request["paths"], "approvals": [approval]}

    def test_approver_becoming_investigator_invalidates_an_existing_protected_claim(self):
        investigation = self.queue_investigation()
        work = self.pending("OBL-PROJECT")
        claim = self.host.claim("product", "worker", now=NOW, work_id=work["work_id"],
                                scope=self.protected_scope(work, "worker"))
        self.assertIsNotNone(claim)
        self.assertIsNotNone(self.host.claim("product", "owner", now=NOW,
                                            work_id=investigation["work_id"]))
        self.assertIn("owner", self.host.observations("product")["implementers"])
        for operation in (lambda: self.host.heartbeat(claim, now=NOW),
                          lambda: self.host.finish(claim, {"status": "pass"}, NOW)):
            with self.assertRaisesRegex(ValueError, "self acceptance|separation of duties"):
                operation()

    def test_first_protected_claim_by_new_worker_remains_valid_after_its_own_participation(self):
        work = self.pending("OBL-PROJECT")
        claim = self.host.claim("product", "new-worker", now=NOW, work_id=work["work_id"],
                                scope=self.protected_scope(work, "new-worker"))
        self.assertIsNotNone(claim)
        self.assertEqual(self.host.observations("product")["implementers"], ["new-worker", "worker"])
        self.assertEqual(self.host.heartbeat(claim, now=NOW)["work_id"], claim["work_id"])
        result = self.host.finish(claim, {"status": "pass"}, NOW)
        self.assertTrue(any(work["subject"] == "OBL-PROJECT" and work["phase"] == "review"
                            for work in result["dispatchable"]))
        self.assertFalse(result["program_completion_authorized"])

    def test_unprotected_execution_continues_when_another_actor_joins_the_target(self):
        investigation = self.queue_investigation()
        work = self.pending("OBL-PROJECT")
        claim = self.host.claim("product", "worker", now=NOW, work_id=work["work_id"])
        self.assertIsNotNone(self.host.claim("product", "analyst", now=NOW,
                                            work_id=investigation["work_id"]))
        self.assertEqual(self.host.heartbeat(claim, now=NOW)["work_id"], claim["work_id"])
        result = self.host.finish(claim, {"status": "pass"}, NOW)
        self.assertTrue(any(work["subject"] == "OBL-PROJECT" and work["phase"] == "review"
                            for work in result["dispatchable"]))

    def test_changed_participant_binding_cannot_reuse_even_an_independent_owners_approval(self):
        investigation = self.queue_investigation()
        work = self.pending("OBL-PROJECT")
        claim = self.host.claim("product", "worker", now=NOW, work_id=work["work_id"],
                                scope=self.protected_scope(work, "worker"))
        self.assertIsNotNone(self.host.claim("product", "analyst", now=NOW,
                                            work_id=investigation["work_id"]))
        self.assertNotIn("owner", self.host.observations("product")["implementers"])
        with self.assertRaisesRegex(ValueError, "independent bound approval"):
            self.host.heartbeat(claim, now=NOW)

    def test_live_reviewer_loses_independence_after_claiming_investigation(self):
        investigation = self.queue_investigation()
        work = self.pending("OBL-PROJECT")
        implementation = self.host.claim("product", "worker", now=NOW, work_id=work["work_id"])
        self.host.finish(implementation, {"status": "pass"}, NOW)
        review = self.host.claim("product", "analyst", now=NOW, phases=["review"],
                                 scope={"max_concurrency": 2})
        self.assertIsNotNone(review)
        self.assertIsNotNone(self.host.claim("product", "analyst", now=NOW,
                                            work_id=investigation["work_id"], scope={"max_concurrency": 2}))
        with self.assertRaisesRegex(ValueError, "no longer independent|separation of duties"):
            self.host.heartbeat(review, now=NOW)


if __name__ == "__main__":
    unittest.main()
