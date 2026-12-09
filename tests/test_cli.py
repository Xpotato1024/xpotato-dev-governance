"""The shell-facing gate must distinguish an open target from a failed command."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from devgov.core import Registry


ROOT = Path(__file__).resolve().parents[1]
NOW = "2026-12-10T00:00:00Z"
REV = "cli-fixture-revision"


class ContinuityCliTests(unittest.TestCase):
    def setUp(self):
        self.registry = Registry(ROOT)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state_path = Path(self.temp.name) / "observations.json"
        self.state = {
            "schema_version": 1, "target_id": "product", "revision": REV,
            "snapshot": self.registry.snapshot, "implementers": ["fixture-worker"],
            "items": {}, "audits": {}, "findings": [],
        }

    def invoke(self, *options):
        self.state_path.write_text(json.dumps(self.state), encoding="utf-8")
        return subprocess.run(
            [sys.executable, "-m", "devgov", "--root", str(ROOT), "reconcile",
             "--target", "product", "--revision", REV, "--as-of", NOW,
             "--state", str(self.state_path), *options],
            cwd=ROOT, capture_output=True, text=True, timeout=10, check=False,
        )

    def fill_claims(self):
        for row in self.registry.continuity["obligations"]:
            self.state["items"][row["id"]] = {
                "state": "accepted", "receipts": [
                    {"id": c["id"], "status": "pass", "reviewer": "fixture-reviewer",
                     "evidence_ref": "test-only-not-authenticated"}
                    for c in row["criteria"]
                ],
            }
        for key in self.registry.continuity["targets"]["product"]["audit_ids"]:
            self.state["audits"][key] = {
                "status": "pass", "reviewer": "fixture-reviewer",
                "evidence_ref": "test-only-not-authenticated",
                "coverage_ref": "test-only-coverage", "unassessed_scope": [],
            }

    def test_successful_report_is_not_successful_target_check(self):
        report, gate = self.invoke(), self.invoke("--check")
        self.assertEqual(report.returncode, 0, report.stderr)
        self.assertEqual(gate.returncode, 1, gate.stderr)
        self.assertEqual(json.loads(report.stdout), json.loads(gate.stdout))
        self.assertEqual(json.loads(gate.stdout)["status"], "action_required")

    def test_waiting_target_does_not_exit_successfully(self):
        self.fill_claims()
        self.state["items"]["OBL-001"] = {
            "state": "running", "lease_until": "2026-12-10T01:00:00Z",
        }
        result = self.invoke("--check")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(json.loads(result.stdout)["status"], "waiting")
        self.assertEqual(json.loads(result.stdout)["next_wakeup_at"], "2026-12-10T01:00:00+00:00")

    def test_structural_check_pass_is_explicitly_not_completion_authority(self):
        self.fill_claims()
        result = self.invoke("--check")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["status"], "structurally_ready_for_trusted_review")
        self.assertFalse(data["program_completion_authorized"])
        self.assertFalse(data["evidence_authenticated"])

    def test_bad_observations_have_distinct_failure_code(self):
        for bad in [None, {**self.state, "schema_version": True},
                    {**self.state, "revision": "outdated"},
                    {**self.state, "audits": {"AUD-001": []}}]:
            with self.subTest(bad=bad):
                self.state = bad
                result = self.invoke("--check")
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertNotIn("Traceback", result.stderr)
