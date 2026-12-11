import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.usage_metrics import collect, sample, summarize


class UsageTests(unittest.TestCase):
    def setUp(self):
        source = dict(revision="a" * 40, source_sha256="1" * 64, dirty=False)
        self.report = dict(kind="local_verification", schema_version=1, stage="pr",
                           executed=True, program_completion_authorized=False,
                           status="pass", duration_s=1.5, source_before=source,
                           source_after=source.copy(), source_unchanged=True,
                           environment={"cwd": "PRIVATE"}, checks=[
                               {"id": "CHK-001", "status": "pass", "argv": ["PRIVATE"]}])

    def row(self, **updates):
        return sample(33, 1, "pull_request", "0.4.5", {**self.report, **updates})

    def test_filters_private_data_and_rejects_inconsistent_success(self):
        self.assertNotIn("PRIVATE", json.dumps(self.row()))
        for patch_data in ({"checks": []}, {"duration_s": float("nan")},
                           {"source_before": {**self.report["source_before"], "dirty": True}},
                           {"stage": "release"}, {"source_after": {}},
                           {"executed": False}, {"program_completion_authorized": True},
                           {"source_unchanged": False}, {"duration_s": True},
                           {"checks": [{"id": "PRIVATE", "status": "failed"}]},
                           {"checks": [{"id": "CHK-001", "status": "timeout"}]}):
            with self.subTest(patch_data=patch_data):
                self.assertEqual(self.row(**patch_data)["status"], "invalid")

    def test_failures_are_observations(self):
        changed = self.row(status="failed", source_unchanged=False, source_after=None)
        self.assertEqual(summarize([changed])["unchanged"], 0)
        row = self.row(status="failed", checks=[{"id": "CHK-001", "status": "not_run"}])
        self.assertEqual(summarize([row])["unpassed"], {"CHK-001": 1})

    @patch.dict("os.environ", GITHUB_RUN_ID="33", GITHUB_RUN_ATTEMPT="1",
                GITHUB_EVENT_NAME="pull_request", GITHUB_SHA="a" * 40)
    def test_receipt_selection_and_revision(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            self.assertEqual(collect(directory)["status"], "missing")
            result = directory / "run-a" / "result.json"
            result.parent.mkdir()
            for content in ("null", "{", "[]", json.dumps(self.report).replace("a" * 40, "b" * 40)):
                result.write_text(content)
                self.assertEqual(collect(directory)["status"], "invalid")
            result.write_text(json.dumps(self.report))
            self.assertEqual(collect(directory)["status"], "pass")
            (directory / "run-b").mkdir()
            (directory / "run-b/result.json").write_text(result.read_text())
            self.assertEqual(collect(directory)["status"], "invalid")

    def test_attempt_keys_and_version_slices(self):
        row = self.row()
        other = dict(row, attempt=2, version=None, duration_s=2.5)
        result = summarize([row, row, other])
        self.assertEqual((result["runs"], result["attempts"], result["distinct_revisions"]), (1, 2, 1))
        self.assertEqual((result["median_s"], result["p95_s"]), (2, 2.5))
        self.assertEqual(summarize([row, other], "0.4.5")["measured"], 1)
        self.assertIsNone(summarize([sample(34, 1, "push", None, None)])["p95_s"])
        with self.assertRaises(ValueError):
            summarize([row, dict(row, duration_s=2)])
        with self.assertRaises(ValueError):
            summarize([dict(row, extra="PRIVATE")])

    def test_coverage_includes_missing_attempts_and_unmatched_events(self):
        runs = [dict(run=33, attempt=2, event="pull_request"),
                dict(run=44, attempt=1, event="push")]
        rows = [self.row(), sample(44, 1, "pull_request", None, None)]
        r = summarize(rows, inventory=runs)
        self.assertEqual(r["coverage"], dict(eligible_attempts=3, matched=1, absent=2,
                                             unmatched_records=1))
        self.assertEqual(r["missing"], 1)

    def test_fixed_baseline(self):
        path = Path(__file__).resolve().parents[1] / "docs/maintainers/usage-baseline.jsonl"
        records = list(map(json.loads, path.read_text().splitlines()))
        r = summarize(records)
        self.assertEqual((r["attempts"], r["passed"], r["failed"], r["missing"]), (40, 34, 1, 5))
        self.assertEqual((r["unchanged"], r["distinct_revisions"], r["unknown_version"]), (35, 35, 12))
        self.assertEqual(r["unpassed"], {"CHK-006": 1})
        self.assertEqual(summarize(records, "0.4.5")["passed"], 3)
