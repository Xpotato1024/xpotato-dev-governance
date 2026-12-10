"""Investigation commands cannot retain independent acceptance authority."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from devgov.core import Registry
from devgov.host import LocalHost
from devgov.policy import EvidenceAuthority, PolicyEngine
from devgov.project import initialize_project


class InvestigationIsolationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / "candidate"
        initialize_project(self.root, "investigation-fixture", "Implement the sample feature",
                           "The sample feature works", [sys.executable, "-c", "pass"])
        (self.root / "src").mkdir()
        self.source = self.root / "src" / "feature.py"
        self.source.write_text("implemented = False\n")
        for argv in (["git", "init", "-q"], ["git", "add", "."],
                     ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                      "commit", "-qm", "investigation fixture"]):
            subprocess.run(argv, cwd=self.root, check=True, capture_output=True)
        self.revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.root, text=True).strip()
        self.registry = Registry(self.root)
        self.authority = EvidenceAuthority.create(self.base / "trust", "investigation-fixture", {
            "worker": {"roles": ["worker"]},
            "analyst": {"roles": ["orchestrator", "independent_reviewer"]},
            "reviewer": {"roles": ["independent_reviewer"]}}, candidate_root=self.root)
        policy = {"schema_version": 1, "project_id": "investigation-fixture", "snapshot": self.registry.snapshot,
                  "grants": [{"actor": actor, "actions": actions, "targets": ["product"],
                              "paths": ["src/feature.py"], "record_ids": ["REQ-PROJECT"],
                              "stages": ["local"], "profiles": ["standard"]}
                             for actor, actions in (("worker", ["execute"]),
                                                    ("analyst", ["execute", "review"]), ("reviewer", ["review"]))],
                  "profiles": {"standard": {"allow_deferred": []}}, "protected_paths": [],
                  "required_gates": {"local": []}, "nonwaivable": [],
                  "debt_budget": {"max_open": 0, "max_risk": 0}}
        engine = PolicyEngine(policy, self.authority)
        self.host = LocalHost(self.registry, self.base / "host.sqlite", self.authority.verify_receipt,
                             authorize_action=engine.evaluate_host_action, project_id="investigation-fixture")
        self.addCleanup(self.host.close)
        self.host.initialize("product", self.revision, ["worker"])
        self.scope = {"paths": ["src/feature.py"], "record_ids": ["REQ-PROJECT"],
                      "risk_profile": "standard", "stage": "local", "timeout_s": 5}
        failed = self.host.run_once("product", {"implement": {
            **self.scope, "actor": "worker", "argv": [sys.executable, "-c", "raise SystemExit(7)"]}})
        self.assertEqual(failed["result"]["status"], "failed")

    def acceptance(self, actor, source_sha256=None):
        obligation = self.registry.continuity["obligations"][0]
        return self.authority.sign(actor, {
            "target_id": "product", "revision": self.revision, "snapshot": self.registry.snapshot,
            "source_sha256": source_sha256 or self.host.current_source(),
            "kind": "obligation", "id": obligation["id"],
            "observation": {"state": "accepted", "receipts": [
                {"id": c["id"], "status": "pass", "evidence_ref": "fixture:independent-review"}
                for c in obligation["criteria"]]}})

    def test_read_only_investigation_runs_but_its_actor_cannot_accept_the_target(self):
        before = self.host.current_source()
        result = self.host.run_once("product", {"investigate": {
            **self.scope, "actor": "analyst", "argv": [sys.executable, "-c",
                "from pathlib import Path; print(Path('src/feature.py').read_text())"]}})
        self.assertTrue(result["executed"])
        self.assertEqual(result["result"]["status"], "pass")
        self.assertEqual(self.host.current_source(), before)
        self.assertEqual(next(work["status"] for work in result["target"]["blocked_work"]
                              if work["phase"] == "investigate"), "awaiting_evidence")
        self.assertIn("analyst", self.host.observations("product")["implementers"])
        with self.assertRaisesRegex(ValueError, "self acceptance|implementation cannot accept"):
            self.host.ingest("product", self.acceptance("analyst"))

    def test_source_change_during_investigation_is_not_success_or_accepted_evidence(self):
        original = self.source.read_text()
        changed = "implemented = True\n"
        self.source.write_text(changed)
        changed_source = self.host.current_source()
        receipt = self.acceptance("reviewer", changed_source)
        self.source.write_text(original)
        before = self.host.current_source()
        code = ("from pathlib import Path; Path('src/feature.py').write_text(" + repr(changed) + "); "
                "print(" + repr(json.dumps({"receipt": receipt})) + ")")
        result = self.host.run_once("product", {"investigate": {
            **self.scope, "actor": "analyst", "argv": [sys.executable, "-c", code]}})
        self.assertEqual(result["result"]["status"], "error")
        self.assertEqual(result["result"]["reason"], "investigation_source_changed")
        self.assertEqual(result["result"]["source_before_sha256"], before)
        self.assertEqual(result["result"]["source_after_sha256"], changed_source)
        self.assertEqual(self.source.read_text(), changed)
        self.assertNotIn("receipt", result["result"])
        self.assertEqual(self.host.db.execute("SELECT COUNT(*) FROM receipts").fetchone()[0], 0)
        self.assertEqual(next(work["status"] for work in result["target"]["blocked_work"]
                              if work["phase"] == "investigate"), "blocked")
        self.assertFalse(result["target"]["program_completion_authorized"])
        with self.assertRaisesRegex(ValueError, "self acceptance|implementation cannot accept"):
            self.host.ingest("product", self.acceptance("analyst"))

    def test_direct_claim_tracks_investigator_before_an_external_runner_starts(self):
        claim = self.host.claim("product", "analyst", phases=["investigate"], scope=self.scope)
        self.assertIsNotNone(claim)
        self.assertIn("analyst", self.host.observations("product")["implementers"])
        with self.assertRaisesRegex(ValueError, "self acceptance|implementation cannot accept"):
            self.host.ingest("product", self.acceptance("analyst"))


if __name__ == "__main__":
    unittest.main()
