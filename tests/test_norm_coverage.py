"""Stage enforcement and source drift in a host-selected mandatory catalog."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from devgov.core import read_json
from devgov.norm_coverage import compare_framework_catalog, framework_norm_catalog
from devgov.norms import norm_inventory
from devgov.policy import EvidenceAuthority, PolicyEngine


NOW = "2026-12-10T00:00:00Z"
ROOT = Path(__file__).resolve().parents[1]


class CatalogGateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.authority = EvidenceAuthority.create(Path(temp.name) / "trust", "test", {
            "publisher": {"roles": ["release_authority"]}, "runner": {"roles": ["runner"]}})
        self.policy = {
            "schema_version": 1, "project_id": "test", "snapshot": "s1",
            "profiles": {"standard": {"allow_deferred": []}}, "nonwaivable": [],
            "grants": [{"actor": "publisher", "actions": ["release"], "targets": ["product"],
                        "paths": ["manual.md"], "record_ids": ["guide"], "stages": ["local", "pr", "release"]}],
            "debt_budget": {"max_open": 0, "max_risk": 0},
            "required_gates": {"local": [], "pr": ["links"], "release": ["links"]},
            "norm_catalog": {"guide": {"source_ref": "guide-rules", "statement": "No broken links.",
                                       "required_stages": ["pr", "release"]}},
            "norms": {"guide": {"source_ref": "guide-rules", "statement": "No broken links.",
                                "mode": "mechanical", "check_ids": ["links"], "criteria": []}},
            "required_norms": {"local": [], "pr": ["guide"], "release": ["guide"]}}

    def decision(self, stage="release", **extra):
        binding = {"project_id": "test", "target_id": "product", "revision": "candidate",
                   "snapshot": "s1", "stage": stage, "source_sha256": "a" * 64}
        gate = self.authority.sign("runner", {**binding, "kind": "verification", "id": "links",
                                             "observation": {"status": "pass"}}, now=NOW)
        request = {**binding, "actor": "publisher", "action": "release", "profile": "standard",
                   "implementers": ["writer"], "paths": ["manual.md"], "record_ids": ["guide"],
                   "gate_receipts": [gate], **extra}
        return PolicyEngine(self.policy, self.authority).evaluate_host_action(request, now=NOW)

    def test_omitted_requirement_cannot_hide_behind_passing_checks_or_candidate_supplied_catalog(self):
        self.assertTrue(self.decision()["allowed"])
        self.policy["required_norms"]["release"].clear()
        result = self.decision(norm_catalog={}, required_norms={"release": []})
        self.assertFalse(result["allowed"])
        self.assertIn("catalog norm omitted", result["reasons"][0])
        coverage = result["norm_assessment"]["inventory"]["coverage"]
        self.assertEqual(coverage["status"], "blocked")
        self.assertEqual(coverage["stages"]["release"]["expected_ids"], ["guide"])
        self.assertEqual(coverage["stages"]["release"]["required_ids"], [])
        self.assertEqual(coverage["stages"]["pr"]["status"], "pass")
        self.assertTrue(self.decision("pr")["allowed"])
        self.policy["required_norms"]["pr"].clear()
        self.policy["norms"].clear()
        self.assertIn("missing catalog norm definition", self.decision()["reasons"][0])

    def test_reverse_check_and_per_stage_gates_prevent_unregistered_enforcement(self):
        self.policy["norm_catalog"]["guide"]["required_stages"] = ["pr"]
        self.assertIn("outside catalog scope", self.decision()["reasons"][0])
        self.policy["norm_catalog"]["guide"]["required_stages"].append("release")
        self.policy["required_gates"]["release"].clear()
        # A valid receipt still cannot stand in for a missing policy-stage mapping.
        self.assertIn("missing from stage gates", self.decision()["reasons"][0])

    def test_source_and_statement_must_match_the_external_catalog_exactly(self):
        for field in ("source_ref", "statement"):
            with self.subTest(field=field):
                norm = self.policy["norms"]["guide"]
                norm[field] += " changed"
                result = self.decision()
                self.assertFalse(result["allowed"])
                self.assertIn(f"catalog {field} mismatch", result["reasons"][0])
                norm[field] = self.policy["norm_catalog"]["guide"][field]

    def test_coverage_distinguishes_an_unmapped_norm_from_missing_evidence(self):
        self.policy["norms"]["guide"].update(mode="unmapped", check_ids=[])
        self.assertIn("unmapped catalog norm", self.decision()["reasons"][0])
        self.policy["norms"]["guide"].update(mode="independent", criteria=[
            {"id": "reader", "statement": "Reader tried every link.", "languages": ["en"]}])
        result = self.decision()
        self.assertEqual(result["norm_assessment"]["inventory"]["coverage"]["status"], "pass")
        self.assertFalse(result["allowed"])
        self.assertIn("missing independent norm acceptance", result["reasons"][0])

    def test_malformed_catalog_cannot_silently_disable_enforcement(self):
        entry = self.policy["norm_catalog"]["guide"]
        for bad in (None, {}, [], {"guide": {**entry, "required_stages": []}},
                    {"guide": {**entry, "required_stages": ["pr", "pr"]}},
                    {"guide": {**entry, "required_stages": ["missing"]}},
                    {"guide": {**entry, "source_ref": " "}}, {"guide": {**entry, "waived": True}}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                PolicyEngine({**self.policy, "norm_catalog": bad}, self.authority)
        del self.policy["norms"], self.policy["required_norms"]
        with self.assertRaisesRegex(ValueError, "norm_catalog requires"):
            PolicyEngine(self.policy, self.authority)


class FrameworkComparisonTests(unittest.TestCase):
    def setUp(self):
        self.framework = read_json(ROOT / "governance/framework.json")
        self.policy = {"norms": {}, "required_norms": {"pr": []}, "required_gates": {"pr": []}}

    def test_no_catalog_legacy_norms_and_partial_catalog_are_distinct(self):
        for policy, expected in (({}, "none"), (self.policy, "norms_only")):
            report = compare_framework_catalog(policy, self.framework)
            self.assertEqual(report["configuration"], expected)
            self.assertEqual(report["status"], "not_configured")
            self.assertEqual(norm_inventory(policy)["coverage"]["status"], "not_configured")
        catalog = framework_norm_catalog(self.framework, ["pr"])
        self.assertEqual({key for key in catalog if key.startswith("P")}, {f"P{i:02}" for i in range(1, 15)})
        self.assertEqual({key for key in catalog if key.startswith("documentation.")},
                         {"documentation." + k for k in self.framework["documentation"]})
        self.policy["norm_catalog"] = {"P01": catalog["P01"]}
        report = compare_framework_catalog(self.policy, self.framework)
        self.assertEqual(report["status"], "blocked")
        self.assertIn("documentation.audience", report["missing_ids"])
        self.assertNotIn("P01", report["missing_ids"])

    def test_source_removals_additions_and_text_drift_do_not_rewrite_policy(self):
        self.policy["norm_catalog"] = framework_norm_catalog(self.framework, ["pr"])
        self.framework["principles"].reverse()
        self.assertEqual(compare_framework_catalog(self.policy, self.framework)["status"], "pass")
        # Matching source text alone establishes neither mapping nor acceptance.
        self.assertEqual(norm_inventory(self.policy)["coverage"]["status"], "blocked")
        self.framework["documentation"]["new_rule"] = "A new requirement."
        del self.framework["documentation"]["languages"]
        self.framework["principles"][0]["statement"] = "A changed requirement."
        self.policy["norm_catalog"]["documentation.audience"]["source_ref"] = "elsewhere"
        prior = deepcopy(self.policy)
        report = compare_framework_catalog(self.policy, self.framework)
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(report["missing_ids"], ["documentation.new_rule"])
        self.assertEqual(report["stale_ids"], ["documentation.languages"])
        self.assertEqual(report["statement_mismatches"], [self.framework["principles"][0]["id"]])
        self.assertEqual(report["source_ref_mismatches"], ["documentation.audience"])
        self.assertEqual(prior, self.policy)

    def test_duplicate_principles_and_unsupported_documentation_values_are_not_dropped(self):
        self.framework["principles"].append(self.framework["principles"][0])
        with self.assertRaisesRegex(ValueError, "duplicate framework principle"):
            framework_norm_catalog(self.framework, ["pr"])
        self.framework["principles"].pop()
        self.framework["documentation"]["new_rule"] = {"statement": "unexpected format"}
        with self.assertRaisesRegex(ValueError, "invalid framework documentation"):
            compare_framework_catalog(self.policy, self.framework)
