"""The shell-facing gate must distinguish an open target from a failed command."""
import json
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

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


class PresentationCliTests(unittest.TestCase):
    def invoke(self, *options):
        return subprocess.run([sys.executable, "-m", "devgov", "--root", str(ROOT), *options],
                              cwd=ROOT, capture_output=True, text=True, input="", timeout=10, check=False)

    def test_version_uses_installed_metadata_before_project_lookup(self):
        from importlib.metadata import PackageNotFoundError, version
        with tempfile.TemporaryDirectory() as empty:
            result = subprocess.run([sys.executable, "-m", "devgov", "--root", empty, "--version"],
                                    cwd=ROOT, capture_output=True, text=True, timeout=10)
        try:
            installed = version("xpotato-dev-governance")
        except PackageNotFoundError:  # Uninstalled source checkout.
            self.assertEqual(result.returncode, 2)
            self.assertIn("package metadata unavailable", result.stderr)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), f"xdg {installed}")

    def test_pretty_preserves_payload_and_exit_status_before_or_after_command(self):
        for command in [("validate",), ("reconcile", "--target", "product", "--revision", REV,
                                       "--as-of", NOW, "--check")]:
            compact = self.invoke(*command)
            self.assertEqual(len(compact.stdout.splitlines()), 1)
            for options in [("--pretty", *command), (*command, "--pretty")]:
                formatted = self.invoke(*options)
                self.assertEqual(formatted.returncode, compact.returncode, formatted.stderr)
                self.assertEqual(json.loads(formatted.stdout), json.loads(compact.stdout))
                self.assertGreater(len(formatted.stdout.splitlines()), 1)

    def test_pretty_initialization_preserves_unicode_goal(self):
        with tempfile.TemporaryDirectory() as folder:
            result = subprocess.run([sys.executable, "-m", "devgov", "--root", folder, "init",
                                     "--project-id", "pretty-fixture", "--goal", "加算を検証する",
                                     "--criterion", "正しい和を返す", "--check-argv", '["python", "-V"]',
                                     "--pretty"], cwd=ROOT, capture_output=True, text=True, timeout=10, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIsInstance(json.loads(result.stdout), dict)
            self.assertGreater(len(result.stdout.splitlines()), 1)
            record = json.loads((Path(folder) / "governance" / "records" / "REQ-PROJECT.json").read_text(encoding="utf-8"))
            self.assertEqual(record["data"]["goal"], "加算を検証する")

    def test_mcp_does_not_emit_pretty_json_in_its_protocol_stream(self):
        result = self.invoke("mcp", "--pretty")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("MCP stdio", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_both_presentations_reject_nonfinite_numbers_before_writing(self):
        from devgov.core import _write_result
        for number in [float("nan"), float("inf"), float("-inf")]:
            for pretty in [False, True]:
                stream = io.BytesIO()
                with self.subTest(number=number, pretty=pretty), patch("devgov.core.sys.stdout", SimpleNamespace(buffer=stream)):
                    with self.assertRaises(ValueError):
                        _write_result({"metric": number}, pretty)
                self.assertEqual(stream.getvalue(), b"")
