"""Exercise typed L0 effects through the actual scoped policy and signer paths."""
from itertools import permutations
import json
from pathlib import Path
import subprocess
import sys
import unittest

from devgov.l0 import analyze_l0
from devgov.policy import PolicyEngine, digest
import test_policy
import test_norms

NOW = test_policy.NOW
LATER = test_policy.LATER
END = "2026-12-10T01:00:00Z"


def rule(name="edit", effect="permit", prefix="src", **changes):
    item = {"id": name, "effect": effect, "actor": "worker", "action": "implement",
            "target": "product", "stage": "local", "profile": "standard",
            "from": NOW, "until": END, **changes}
    if "path" not in changes:
        item["prefix"] = prefix
    return item


def config(*rows):
    return {"schema_version": 1, "authority": "owner", "rules": list(rows)}


class L0Tests(unittest.TestCase):
    def setUp(self):
        fixture = test_policy.PolicyTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.fixture = fixture
        self.policy, self.request, self.authority = fixture.policy, fixture.request, fixture.authority
        self.policy["l0"] = config(rule())

    def decide(self, now=NOW, **kwargs):
        return PolicyEngine(self.policy, self.authority).evaluate(self.request, now, **kwargs)

    def test_legacy_is_explicit_and_l0_cannot_grant_or_waive(self):
        cfg = self.policy.pop("l0")
        self.assertEqual(self.decide()["l0_assessment"]["status"], "not_configured")
        self.policy["l0"] = cfg
        self.assertTrue(self.decide()["allowed"])
        self.request["unresolved_conditions"] = ["secret_exposure"]
        self.assertFalse(self.decide()["allowed"])
        self.request["unresolved_conditions"] = []
        self.policy["grants"].clear()
        self.assertFalse(self.decide()["allowed"])

    def test_overlap_witness_actually_denies_and_other_paths_continue(self):
        self.policy["l0"] = config(rule(), rule("stop", "deny", "src/private", **{"from": LATER}))
        report = analyze_l0(self.policy)
        self.assertEqual(report["status"], "blocked")
        witness = report["conflicts"][0]["witness"]
        self.assertEqual(witness["path"], "src/private")
        self.request["paths"] = [witness["path"]]
        self.assertEqual(self.decide()["valid_until"], witness["at"])
        blocked = self.decide(witness["at"])
        self.assertFalse(blocked["allowed"])
        self.assertEqual(blocked["l0_assessment"]["escalation"], "L0")
        self.request["paths"] = ["src/private-other/a"]
        self.assertTrue(self.decide(LATER)["allowed"])
        self.request["paths"].append("src/private/b")
        self.assertFalse(self.decide(LATER)["allowed"])

    def test_notice_identity_does_not_authorize_or_mix_conflicts(self):
        self.policy["l0"] = config(rule(), rule("stop", "deny", "src"))
        self.request["paths"] = ["src/a", "src/b"]

        def key(**changes):
            request = {**self.request, **changes}
            result = PolicyEngine(self.policy, self.authority).evaluate(request, NOW)
            self.assertFalse(result["allowed"])
            return result["l0_assessment"]["notification_key"]

        original = key()
        self.assertEqual(original, key(paths=["src/b", "src/a"]))
        for change in ({"paths": ["src/a"]}, {"revision": "next"}, {"source_sha256": "a" * 64}):
            self.assertNotEqual(original, key(**change))
        self.policy["l0"]["rules"][1]["id"] = "another-stop"
        self.assertNotEqual(original, key())
        self.policy["l0"]["rules"][1]["restricts"] = ["edit"]
        self.assertNotIn("notification_key", self.decide()["l0_assessment"])

    def test_explicit_restriction_and_narrow_exception_do_not_mask_another_deny(self):
        rows = [rule(), rule("deny", "deny", "src/private", restricts=["edit"], except_permits=["one"]),
                rule("one", path="src/private/a", until=LATER)]
        for order in permutations(rows):
            self.policy["l0"] = config(*order)
            analysis = analyze_l0(self.policy)
            self.assertEqual((analysis["status"], len(analysis["restrictions"]), len(analysis["exceptions"])),
                             ("pass", 1, 1))
            self.request["paths"] = ["src/private/b"]
            self.assertFalse(self.decide()["allowed"])
            self.request["paths"] = ["src/private/a"]
            self.assertTrue(self.decide()["allowed"])
            self.assertFalse(self.decide(LATER)["allowed"])
            self.policy["l0"]["rules"].append(rule("emergency", "deny", "src"))
            self.assertFalse(self.decide()["allowed"])

    def test_exception_cannot_amplify_grant_or_bypass_hard_conditions(self):
        self.policy["l0"] = config(rule(), rule("deny", "deny", "src/private",
                                    restricts=["edit"], except_permits=["one"]),
                                    rule("one", path="src/private/a"))
        self.request.update(paths=["src/private/a"], source_sha256="a" * 64)
        self.assertTrue(self.decide()["allowed"])

        def rejected_for(reason):
            result = self.decide()
            self.assertFalse(result["allowed"])
            self.assertEqual(result["l0_assessment"]["status"], "pass")
            self.assertEqual(result["reasons"], [reason])

        self.request["unresolved_conditions"] = ["secret_exposure"]
        rejected_for("unresolved nonwaivable condition")
        self.request["unresolved_conditions"] = []
        self.policy["required_gates"]["local"] = ["CHK-1"]
        rejected_for("missing or failed mandatory gate")
        self.policy["required_gates"]["local"] = []
        self.policy["grants"].clear()
        rejected_for("no scoped action grant")

    def test_root_overlap_explicitly_reports_all_paths(self):
        self.policy["l0"] = config(rule(prefix="."), rule("stop", "deny", "."))
        witness = analyze_l0(self.policy)["conflicts"][0]["witness"]
        self.assertEqual(witness["path_prefix"], ".")
        self.assertEqual(witness["path"], "example")
        self.request["paths"] = ["src/app.py"]
        self.assertFalse(self.decide()["allowed"])

    def test_open_end_disjoint_scopes_and_component_prefixes(self):
        for other in [rule("stop", "deny", "src2"), rule("stop", "deny", actor="owner"),
                      rule("stop", "deny", stage="merge"), rule("stop", "deny", action="waive"),
                      rule("stop", "deny", profile="critical"), rule("stop", "deny", target="elsewhere"),
                      rule("stop", "deny", **{"from": LATER})]:
            self.policy["l0"] = config(rule(until=LATER), other)
            self.assertEqual(analyze_l0(self.policy)["conflicts"], [])
        self.assertFalse(self.decide(LATER)["allowed"])

    def test_invalid_fields_links_principals_and_noncanonical_paths_fail_closed(self):
        for bad in [rule(priority=100), rule(actor="ghost"), rule(effect="allow"), rule(action="unknown"),
                    rule(until=NOW), rule(until="2026-12-10T01:00:00"), rule(prefix="src/"),
                    rule(prefix="../src"), rule(prefix="src/*"), rule(path="."), rule(path="src//app"),
                    rule(path="src/./app"), rule(path="src/\napp"), rule(prefix="src\\app"),
                    {**rule(), "path": "src"}, rule(effect="deny", except_permits=["missing"])]:
            self.policy["l0"] = config(bad)
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.decide()
        for cfg in [None, config(), config(rule(), rule()), {**config(rule()), "authority": "worker"},
                    config(rule(), rule("stop", "deny", except_permits=["edit"])),
                    config(rule(), rule("stop", "deny", "src/private", except_permits=["edit"]))]:
            self.policy["l0"] = cfg
            with self.assertRaises(ValueError):
                self.decide()

    def test_all_paths_require_permits_even_if_granted_and_empty_is_denied(self):
        self.policy["l0"] = config(rule(path="src/app.py"))
        for paths in [[], ["src/app.py", "src/z"], ["src/app.py/child"]]:
            self.request["paths"] = paths
            self.assertFalse(self.decide()["allowed"])

    def test_grant_fields_cannot_be_interpreted_as_substrings_or_character_globs(self):
        self.policy["l0"] = config(rule(prefix="."))
        grant = self.policy["grants"][0]
        for key, invalid in [("actions","no_implement"), ("paths","src/*"), ("targets","not_product"),
                             ("record_ids","*"), ("stages","nonlocal"), ("profiles","substandard")]:
            with self.subTest(key=key):
                self.policy["grants"][0] = {**grant, key:invalid}
                self.request["paths"] = ["secrets/key"] if key == "paths" else ["src/app.py"]
                self.assertFalse(self.decide()["allowed"])

    def test_malformed_protection_and_expiry_cannot_drop_approval_requirements(self):
        self.policy["protected_paths"] = "src/app.py"
        with self.assertRaises(ValueError):
            self.decide()
        self.policy["protected_paths"] = []
        self.policy["profiles"]["standard"]["allow_deferred"] = "not_technical_debt"
        with self.assertRaises(ValueError):
            self.decide(waivers=[self.fixture.waiver()])
        self.policy["profiles"]["standard"]["allow_deferred"] = []
        for value in (False, "", 0):
            self.policy["grants"][0]["expires_at"] = value
            self.assertFalse(self.decide()["allowed"])

    def test_l0_rejects_aliases_instead_of_normalizing_away_a_restriction(self):
        for name in ["か\u3099", "bad\u202e", "line\u0085", "\ud800"]:
            with self.subTest(name=repr(name)):
                self.request["paths"] = ["src/"+name]
                self.assertFalse(self.decide()["allowed"])
                with self.assertRaises(ValueError):
                    analyze_l0({**self.policy,"l0":config(rule(path="src/"+name))})

    def test_trust_store_rotation_must_retain_project_identity(self):
        engine = PolicyEngine(self.policy, self.authority)
        trust = self.authority.root / "trust.json"
        data = json.loads(trust.read_text())
        data["project_id"] = "other"
        trust.write_text(json.dumps(data))
        self.assertFalse(engine.evaluate(self.request, NOW)["allowed"])

    def test_sensitive_direct_action_also_requires_its_role(self):
        for action in ("approve_protected_change", "merge", "deploy", "rollback"):
            self.policy["l0"] = config(rule(action=action))
            self.policy["grants"][0]["actions"] = [action]
            self.request["action"] = action
            self.assertFalse(self.decide()["allowed"])

    def test_unknown_shapes_cannot_bypass_nonwaivable_conditions_or_static_analysis(self):
        for bad in ("secret_exposure", {"any": "secret_exposure"}, [False]):
            self.request["unresolved_conditions"] = bad
            self.assertFalse(self.decide()["allowed"])
        for key, value in [("profiles","nonstandard"),("required_gates","nonlocal")]:
            with self.assertRaises(ValueError):
                analyze_l0({**self.policy, key:value})

    def test_live_authority_revocation_invalidates_an_existing_engine(self):
        engine = PolicyEngine(self.policy, self.authority)
        self.assertTrue(engine.evaluate(self.request, NOW)["allowed"])
        trust = self.authority.root / "trust.json"
        data = json.loads(trust.read_text())
        data["principals"]["owner"]["active"] = False
        trust.write_text(json.dumps(data))
        self.assertFalse(engine.evaluate(self.request, NOW)["allowed"])

    def test_bound_protected_approval_and_waiver_need_separate_effects(self):
        self.request["paths"] = ["governance/c.json"]
        self.policy["l0"] = config(rule(prefix="."))
        approval = self.authority.sign("owner", {**test_policy.BINDING, "kind":"authorization",
            "id":"app", "request_sha256":digest(self.request)}, now=NOW)
        self.assertFalse(self.decide(approvals=[approval])["allowed"])
        self.policy["l0"]["rules"].append(rule("approve", actor="owner", action="approve_protected_change",
                                                prefix="governance", until=LATER))
        result = self.decide(approvals=[approval])
        self.assertTrue(result["allowed"], result)
        self.assertEqual(result["valid_until"], "2026-12-10T00:30:00+00:00")
        self.request["paths"] = ["src/app.py"]
        waiver = self.fixture.waiver()
        self.assertFalse(self.decide(waivers=[waiver])["allowed"])
        self.policy["l0"]["rules"].append(rule("waiver", actor="owner", action="waive"))
        self.assertTrue(self.decide(waivers=[waiver])["allowed"])

    def test_norm_signer_cannot_skip_current_l0_policy(self):
        fixture = test_norms.NormTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.policy["l0"] = config(rule("publish", actor="release", action="release",
                                           prefix="docs", stage="release"))
        fixture.complete()
        self.assertFalse(fixture.evaluate(host=True)["allowed"])
        fixture.policy["l0"]["rules"].append(rule("read", actor="reviewer", action="accept",
                                                  prefix="docs", stage="release", until=LATER))
        decision = fixture.evaluate(host=True)
        self.assertTrue(decision["allowed"], decision)
        self.assertEqual(decision["valid_until"], "2026-12-10T00:30:00+00:00")
        self.assertFalse(fixture.evaluate(now=LATER, host=True)["allowed"])

    def test_cli_distinguishes_static_witness_missing_coverage_and_open_action(self):
        path = self.fixture.root / "policy.json"
        def invoke(*args, error=False):
            path.write_text(json.dumps(self.policy))
            run = subprocess.run([sys.executable,"-m","devgov",*args],cwd=Path(__file__).resolve().parents[1],
                                 text=True, capture_output=True, timeout=10)
            if error:
                self.assertEqual(run.returncode, 2)
                self.assertIn("l0_input_error: empty L0 rules", run.stderr)
                return
            self.assertIn(run.returncode, (0, 1), run.stderr)
            return run.returncode, json.loads(run.stdout)
        opts = ("policy-conflicts","--policy",str(path),"--trust-dir",str(self.authority.root))
        cfg = self.policy.pop("l0")
        code, result = invoke(*opts)
        self.assertEqual((code, result["diagnostic"]), (1, "l0_not_configured"))
        self.policy["l0"] = config()
        invoke(*opts, error=True)
        self.policy["l0"] = config(rule("freeze", "deny"))
        for check, expected in ((opts[:-2], "unchecked"), (opts, "checked")):
            code, result = invoke(*check)
            self.assertEqual((code, result["diagnostic"]), (0, "l0_static_pass_" + expected))
            self.assertFalse(result["permission_granted"])
        self.policy["l0"] = cfg
        self.policy["l0"]["rules"].append(rule("freeze","deny",path="src/z"))
        code, result = invoke(*opts)
        self.assertEqual(code,1)
        self.assertFalse(result["permission_granted"])
        self.assertEqual(result["diagnostic"], "l0_conflict")
        self.assertEqual(result["conflicts"][0]["witness"]["path"], "src/z")
        code, suggested = invoke("norm-catalog","--stage","pr")
        self.assertEqual(code, 0)
        self.assertIn("P14", suggested["norm_catalog"])
        self.assertIn("documentation.audience", suggested["norm_catalog"])
        code, report = invoke("norms","--policy",str(path),"--check-framework")
        self.assertEqual(code, 1)
        self.assertEqual(report["framework_comparison"]["status"], "not_configured")
