"""Exercise one-shot publication with real Git trees and signed observations.

Use a disposable two-parent test merge to compare the clean-worktree oracle
with the object-only reader. Change one trusted input at a time and require
zero side effects on rejection, including changes during the last live read.
These integration tests run in the unit discovery budget without network I/O.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock

from devgov.core import canonical, read_json
from devgov.norms import norm_acceptance_binding
from devgov.policy import EvidenceAuthority, PolicyEngine, digest
from devgov.publication import PublicationController, merge_candidate
from devgov.verification import source_snapshot


class PublicationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.repo = Path(directory.name)

        def git(*args):
            return subprocess.check_output(["git", "-C", str(cls.repo), *args], text=True).strip()

        git("init", "-q")
        git("config", "user.name", "Publication test")
        git("config", "user.email", "fixture@example.invalid")
        git("config", "core.filemode", "true")
        git("config", "commit.gpgsign", "false")
        (cls.repo / "protected").write_text("renamed")
        (cls.repo / "removed").write_text("deleted")
        (cls.repo / "mode").write_text("content")
        git("add", "-A")
        git("commit", "-qm", "base")
        base = git("rev-parse", "HEAD")
        (cls.repo / "protected").rename(cls.repo / "renamed")
        (cls.repo / "removed").unlink()
        (cls.repo / "mode").chmod(0o755)
        (cls.repo / "link").symlink_to("renamed")
        (cls.repo / "日本語").write_bytes(b"\0binary\n")
        git("add", "-A")
        git("commit", "-qm", "candidate")
        head = git("rev-parse", "HEAD")
        tested = git("commit-tree", "HEAD^{tree}", "-p", base, "-p", head, "-m", "CI merge")
        cls.refs = {"base_sha": base, "head_sha": head, "tested_sha": tested}
        cls.clean = source_snapshot(cls.repo)
        # A publication host may be on a different branch with a dirty index.
        # It must obtain the checked content only from the tested Git tree.
        (cls.repo / "renamed").write_text("unreviewed")
        git("add", "renamed")
        cls.candidate = merge_candidate(cls.repo, **cls.refs)

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        control = Path(directory.name)
        self.policy_path = control / "policy.json"
        self.authority = EvidenceAuthority.create(control / "trust", "fixture", {
            "publisher": {"roles": ["release_authority"]}, "runner": {"roles": ["runner"]},
            "reader": {"roles": ["independent_reviewer"]}, "owner": {"roles": ["governance_owner"]}})
        scope = {"targets": ["product"], "paths": ["*"], "record_ids": ["*"],
                 "stages": ["pr"], "profiles": ["standard"]}
        grants = {"publisher": "merge", "reader": "accept", "owner": "approve_protected_change"}
        clock = datetime.now(timezone.utc)
        rule = {"effect": "permit", "target": "product", "stage": "pr", "profile": "standard", "prefix": ".",
                "from": (clock - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "until": (clock + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")}
        norm = {"statement": "A reader can complete first use.", "source_ref": "example"}
        self.policy = {"schema_version": 1, "project_id": "fixture", "snapshot": "policy-revision",
            "grants": [{**scope, "actor": actor, "actions": [action]} for actor, action in grants.items()],
            "protected_paths": ["protected"], "required_gates": {"pr": ["github-pr-ci"]},
            "profiles": {"standard": {"allow_deferred": []}},
            "nonwaivable": ["missing_required_independent_acceptance"],
            "debt_budget": {"max_open": 0, "max_risk": 0},
            "l0": {"schema_version": 1, "authority": "owner",
                   "rules": [{**rule, "actor": actor, "id": action, "action": action}
                             for actor, action in grants.items()]},
            "norms": {"docs": {**norm, "mode": "hybrid", "check_ids": ["github-pr-ci"],
                               "criteria": [{"id": "read", "statement": "Read the guide.", "languages": ["ja"]}]}},
            "required_norms": {"pr": ["docs"]},
            "norm_catalog": {"docs": {**norm, "required_stages": ["pr"]}}}
        self.binding = {"project_id": "fixture", "snapshot": "policy-revision",
                        "revision": self.refs["head_sha"], "target_id": "product"}
        source = self.clean["source_sha256"]
        self.expected = {"repository": "org/repo", "pull_number": 3, "base_ref": "main",
            **self.refs, "state": "open", "ci": {"event": "pull_request", "run_id": 4, "run_attempt": 1,
            "workflow_id": 12, "status": "completed", "conclusion": "success", "head_sha": self.refs["head_sha"],
            "tested_sha": self.refs["tested_sha"], "source_sha256": source}}
        self.request = {**self.binding, "actor": "publisher", "action": "merge", "stage": "pr",
                        "profile": "standard", "implementers": ["worker"], "paths": self.candidate["paths"].copy(),
                        "record_ids": ["CON-1"], "source_sha256": source}
        self.request["gate_receipts"] = [self.authority.sign("runner", {**self.binding,
            "kind": "verification", "id": "github-pr-ci", "stage": "pr", "source_sha256": source,
            "observation": {"status": "pass", "publication": self.expected},
            "evidence_ref": "ci-artifact", "evidence_sha256": "b" * 64})]
        self.accept_and_approve()
        self.merge = Mock(return_value="submitted")
        self.observe = Mock(return_value=self.expected)

    def accept_and_approve(self):
        self.request["acceptance_receipts"] = [self.authority.sign("reader", {
            **norm_acceptance_binding(self.policy, self.request, "docs", "read"), "status": "accepted",
            "evidence_ref": "report", "evidence_sha256": "c" * 64})]
        self.approve()

    def approve(self):
        self.request.pop("approvals", None)
        self.request["approvals"] = [self.authority.sign("owner", {**self.binding,
            "kind": "authorization", "id": "approval", "request_sha256": digest(self.request)})]

    def controller(self):
        self.policy_path.write_bytes(canonical(self.policy))
        return PublicationController(self.repo, policy_path=self.policy_path,
                                     policy_sha256=digest(self.policy), trust_dir=self.authority.root)

    def submit(self, controller=None):
        return (controller or self.controller()).run(self.request, expected=self.expected,
                                                    observe=self.observe, merge=self.merge)

    def test_checked_tree_includes_deletion_rename_origin_symlink_and_mode_change(self):
        self.assertEqual(self.candidate["source_sha256"], self.clean["source_sha256"])
        self.assertEqual(self.candidate["paths"], ["link", "mode", "protected", "removed", "renamed", "日本語"])
        for omitted in ("removed", "protected"):
            with self.subTest(omitted=omitted), self.assertRaisesRegex(ValueError, "complete changed"):
                self.request["paths"] = [path for path in self.candidate["paths"] if path != omitted]
                self.submit()
        self.merge.assert_not_called()

    def test_checked_tree_requires_ordered_parents_and_distinct_full_shas(self):
        for refs in ({"head_sha": self.refs["base_sha"]}, {"head_sha": "main"},
                     {"base_sha": self.refs["head_sha"], "head_sha": self.refs["base_sha"]}):
            with self.subTest(refs=refs), self.assertRaises(ValueError):
                merge_candidate(self.repo, **{**self.refs, **refs})

    def test_single_submission_binds_both_refs_and_does_not_authorize_completion(self):
        controller = self.controller()
        result = self.submit(controller)
        self.assertEqual(self.observe.call_count, 2)
        self.assertTrue(result["decision"]["allowed"])
        self.assertFalse(result["program_completion_authorized"])
        self.assertEqual(result["result"], "submitted")
        with self.assertRaisesRegex(ValueError, "consumed"):
            self.submit(controller)
        self.merge.assert_called_once_with(expected_base_sha=self.refs["base_sha"],
                                           expected_head_sha=self.refs["head_sha"], tested_sha=self.refs["tested_sha"])

    def test_valid_release_cannot_bypass_explicit_l0_merge_denial(self):
        grant = next(g for g in self.policy["grants"] if g["actor"] == "publisher")
        grant["actions"].append("release")
        rules = self.policy["l0"]["rules"]
        merge_rule = next(r for r in rules if r["action"] == "merge")
        rules.append({**merge_rule, "id": "release", "action": "release"})
        merge_rule["effect"] = "deny"
        with self.assertRaisesRegex(ValueError, "L0 denied merge"):
            self.submit()
        self.request["action"] = "release"
        self.accept_and_approve()
        decision = PolicyEngine(self.policy, self.authority).evaluate_host_action(self.request)
        self.assertTrue(decision["allowed"], decision["reasons"])
        with self.assertRaisesRegex(ValueError, "head-bound merge"):
            self.submit()
        self.merge.assert_not_called()

    def test_transport_failure_cannot_implicitly_replay_merge(self):
        controller = self.controller()
        self.merge.side_effect = TimeoutError("service outcome unknown")
        with self.assertRaises(TimeoutError):
            self.submit(controller)
        with self.assertRaisesRegex(ValueError, "consumed"):
            self.submit(controller)
        self.merge.assert_called_once()

    def test_pr_or_ci_drift_between_observations_blocks_submission(self):
        for field in ("base_sha", "head_sha", "tested_sha", "pull_number", "base_ref", "repository", "state", "ci"):
            changed = deepcopy(self.expected)
            if field == "ci":
                changed["ci"]["run_attempt"] += 1
            else:
                changed[field] = "changed"
            self.observe.side_effect = [self.expected, changed]
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "observation changed"):
                self.submit()
        self.merge.assert_not_called()

    def test_successful_receipt_for_another_ci_run_cannot_be_reused(self):
        self.expected["ci"]["run_id"] += 1
        with self.assertRaisesRegex(ValueError, "signed CI receipt"):
            self.submit()
        self.merge.assert_not_called()

    def test_malformed_incomplete_or_failed_observations_never_submit(self):
        ci = self.expected["ci"].copy()
        for change in ({"event": "push"}, {"status": "queued"}, {"conclusion": "failure"},
                       {"run_id": True}, {"head_sha": "a" * 40}, {"tested_sha": "f" * 40},
                       {"source_sha256": "a" * 64}):
            self.expected["ci"] = {**ci, **change}
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.submit()
        self.merge.assert_not_called()

    def test_missing_or_vacuous_policy_cannot_admit_publication(self):
        original = deepcopy(self.policy)
        for key in ("l0", "norm_catalog", "required_gates", "required_norms", "criteria"):
            self.policy = deepcopy(original)
            if key in ("l0", "norm_catalog"):
                del self.policy[key]
            elif key == "criteria":
                self.policy["norms"]["docs"].update(mode="mechanical", criteria=[])
            else:
                self.policy[key]["pr"] = []
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.submit()
        self.merge.assert_not_called()

    def test_no_inference_from_a_green_check_without_current_authority(self):
        original = deepcopy(self.request)
        for key in ("approvals", "acceptance_receipts", "gate_receipts", "implementers"):
            self.request = deepcopy(original)
            del self.request[key]
            if key != "approvals":
                self.approve()
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.submit()
        self.merge.assert_not_called()

    def test_candidate_cannot_supply_external_policy_or_trust(self):
        for key in ("policy_path", "trust_dir"):
            paths = {"policy_path": self.policy_path, "trust_dir": self.authority.root, key: self.repo / key}
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "outside"):
                PublicationController(self.repo, policy_sha256=digest(self.policy), **paths)

    def test_last_observation_cannot_mask_policy_or_reviewer_revocation(self):
        def rotate():
            if self.observe.call_count == 2:
                if change == "policy":
                    self.policy_path.write_bytes(canonical({**self.policy, "protected_paths": []}))
                else:
                    path = self.authority.root / "trust.json"
                    config = read_json(path)
                    config["principals"]["reader"]["active"] = False
                    path.write_bytes(canonical(config))
            return self.expected

        for change in ("policy", "reviewer"):
            self.observe = Mock(side_effect=rotate)
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "policy changed|revoked|inactive"):
                self.submit()
        self.merge.assert_not_called()
