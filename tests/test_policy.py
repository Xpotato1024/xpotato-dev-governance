from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from devgov.policy import EvidenceAuthority, PolicyEngine, digest, verify_evidence_file


NOW = "2026-12-10T00:00:00Z"
LATER = "2026-12-10T00:30:00Z"
BINDING = {"project_id": "xdg-fixture", "target_id": "product", "revision": "candidate-1", "snapshot": "policy-1"}


class AuthorityFixture:
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.authority = EvidenceAuthority.create(self.root / "trust", "xdg-fixture", {
            "worker": {"roles": ["worker"]}, "reviewer": {"roles": ["independent_reviewer"]},
            "runner": {"roles": ["runner"]}, "owner": {"roles": ["governance_owner"]},
            "release": {"roles": ["release_authority"]},
            "restricted": {"roles": ["independent_reviewer"], "targets": ["different-target"]},
        })

    def receipt(self, actor="reviewer", **changes):
        payload = {**BINDING, "kind": "obligation", "id": "OBL-1", "observation": {"state": "accepted"}, **changes}
        return self.authority.sign(actor, payload, now=NOW)


class AuthorityTests(AuthorityFixture, unittest.TestCase):

    def test_sign_verify_and_expected_role_without_mutating_input(self):
        envelope = self.receipt()
        before = deepcopy(envelope)
        value = self.authority.verify_receipt(envelope, {**BINDING, "required_role": "independent_reviewer", "implementers": ["worker"]}, LATER)
        self.assertEqual(value["actor"], "reviewer")
        self.assertEqual(value["payload"]["id"], "OBL-1")
        self.assertEqual(value["roles"], ["independent_reviewer"])
        self.assertEqual(envelope, before)
        value["payload"]["id"] = "changed"
        self.assertEqual(envelope["payload"]["id"], "OBL-1")

    def test_tampered_signed_claim_cannot_become_accepted(self):
        envelope = self.receipt(observation={"state": "open"})
        envelope["payload"]["observation"]["state"] = "accepted"
        envelope["payload_sha256"] = digest(envelope["payload"])
        with self.assertRaisesRegex(ValueError, "signature"):
            self.authority.verify_receipt(envelope, BINDING, LATER)

    def test_verified_true_and_claimed_roles_do_not_create_authority(self):
        with self.assertRaisesRegex(ValueError, "envelope"):
            self.authority.verify_receipt({"verified": True, "actor": "reviewer", "roles": ["independent_reviewer"]}, BINDING, NOW)
        with self.assertRaisesRegex(ValueError, "cannot issue"):
            self.receipt(actor="worker", roles=["independent_reviewer"])

    def test_wrong_candidate_policy_target_project_are_rejected(self):
        receipt = self.receipt()
        for key in BINDING:
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "binding mismatch"):
                self.authority.verify_receipt(receipt, {**BINDING, key: "other"}, NOW)

    def test_expired_future_and_self_review_are_rejected(self):
        receipt = self.receipt()
        for date in ["2026-12-09T23:59:59Z", "2026-12-10T01:00:00Z"]:
            with self.subTest(date=date), self.assertRaisesRegex(ValueError, "expired or future"):
                self.authority.verify_receipt(receipt, BINDING, date)
        with self.assertRaisesRegex(ValueError, "self acceptance"):
            self.authority.verify_receipt(receipt, {**BINDING, "implementers": ["reviewer"]}, NOW)

    def test_completion_requires_release_role(self):
        with self.assertRaisesRegex(ValueError, "cannot issue"):
            self.receipt(kind="completion")
        receipt = self.receipt(actor="release", kind="completion")
        self.assertEqual(self.authority.verify_receipt(receipt, {**BINDING, "required_role": "release_authority"}, NOW)["actor"], "release")

    def test_model_evaluation_binds_profile_and_evaluator(self):
        receipt = self.receipt(kind="model_evaluation", profile_digest="a" * 64, evaluator_actor="reviewer")
        self.assertEqual(self.authority.verify_receipt(receipt, {**BINDING, "profile_digest": "a" * 64}, NOW)["actor"], "reviewer")
        with self.assertRaisesRegex(ValueError, "evaluator"):
            self.receipt(kind="model_evaluation", evaluator_actor="someone-else")

    def test_target_scope_and_signer_substitution_rejected(self):
        with self.assertRaisesRegex(ValueError, "target out of scope"):
            self.receipt(actor="restricted")
        with self.assertRaisesRegex(ValueError, "principal or project"):
            self.receipt(actor="reviewer", **{"project_id": "other"})
        envelope = self.receipt()
        envelope["actor"] = "owner"
        with self.assertRaises(ValueError):
            self.authority.verify_receipt(envelope, BINDING, NOW)

    def test_key_revocation_is_seen_by_existing_authority_object(self):
        receipt = self.receipt()
        path = self.authority.root / "trust.json"
        config = json.loads(path.read_text())
        config["principals"]["reviewer"]["active"] = False
        path.write_text(json.dumps(config))
        with self.assertRaisesRegex(ValueError, "revoked"):
            self.authority.verify_receipt(receipt, BINDING, NOW)

    def test_evidence_file_digest_is_checked(self):
        path = self.root / "receipt.log"
        path.write_bytes(b"observed output")
        expected = hashlib.sha256(path.read_bytes()).hexdigest()
        self.assertTrue(verify_evidence_file(path, expected))
        path.write_bytes(b"modified output")
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            verify_evidence_file(path, expected)

    def test_key_material_never_inside_candidate_and_not_overwritten(self):
        candidate = self.root / "repo"
        candidate.mkdir()
        with self.assertRaisesRegex(ValueError, "outside"):
            EvidenceAuthority.create(candidate / "trust", "x", {"a": {"roles": ["worker"]}}, candidate_root=candidate)
        with self.assertRaisesRegex(ValueError, "already exists"):
            EvidenceAuthority.create(self.authority.root, "x", {"a": {"roles": ["worker"]}})

    def test_malformed_signature_rejected_as_validation_error(self):
        for signature in ["💥", "a", None, 4]:
            envelope = self.receipt()
            envelope["signature"] = signature
            with self.subTest(signature=signature), self.assertRaises(ValueError):
                self.authority.verify_receipt(envelope, BINDING, NOW)


class PolicyTests(AuthorityFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.policy = {"schema_version": 1, "project_id": BINDING["project_id"], "snapshot": BINDING["snapshot"],
            "grants": [{"actor": "worker", "actions": ["implement"], "targets": ["product"],
                        "paths": ["src/*", "governance/*"], "record_ids": ["CON-1"],
                        "stages": ["local", "merge"], "profiles": ["standard"]},
                       {"actor": "reviewer", "actions": ["review"], "targets": ["product"],
                        "paths": ["src/*"], "record_ids": ["CON-1"]},
                       {"actor": "owner", "actions": ["approve_protected_change"], "targets": ["product"],
                        "paths": ["governance/*"], "record_ids": ["CON-1"],
                        "stages": ["local", "merge"], "profiles": ["standard"]},
                       {"actor": "owner", "actions": ["waive"], "targets": ["product"],
                        "paths": ["src/*"], "record_ids": ["CON-1"],
                        "stages": ["local", "merge"], "profiles": ["standard"]}],
            "protected_paths": ["governance/*"], "required_gates": {"local": [], "merge": ["CHK-1"]},
            "profiles": {"standard": {"allow_deferred": ["technical_debt"]}, "critical": {"allow_deferred": []}},
            "nonwaivable": ["missing_required_independent_acceptance", "secret_exposure"],
            "debt_budget": {"max_open": 2, "max_risk": 5}}
        self.request = {**BINDING, "actor": "worker", "action": "implement", "profile": "standard",
                        "stage": "local", "paths": ["src/app.py"], "record_ids": ["CON-1"], "implementers": ["worker"]}

    def evaluate(self, **kwargs):
        return PolicyEngine(self.policy, self.authority).evaluate(self.request, now=NOW, **kwargs)

    def waiver(self, identifier="W-1", risk=2, **changes):
        payload = {**BINDING, "kind": "waiver", "id": identifier, "scope": self.request["paths"],
                   "record_ids": self.request["record_ids"], "profile": "standard", "risk": risk,
                   "category": "technical_debt", "reason": "bounded lower value cleanup", "owner": "worker",
                   "expires_at": "2026-12-10T00:45:00Z", "exit_condition": "next planned cleanup",
                   "evidence_ref": "digest:fixture", "target_stage": "local", **changes}
        return self.authority.sign("owner", payload, now=NOW)

    def test_scoped_grant_passes_and_out_of_scope_cannot(self):
        self.assertTrue(self.evaluate()["allowed"])
        for key, value in [("paths", ["../secret"]), ("paths", ["other/file"]), ("record_ids", ["CON-other"]),
                           ("target_id", "other"), ("snapshot", "old"), ("action", "release")]:
            old = self.request[key]
            self.request[key] = value
            with self.subTest(key=key, value=value):
                self.assertFalse(self.evaluate()["allowed"])
            self.request[key] = old

    def test_protected_change_requires_bound_independent_approval(self):
        self.request["paths"] = ["governance/policy.json"]
        self.assertFalse(self.evaluate()["allowed"])
        proof = self.authority.sign("owner", {**BINDING, "kind": "authorization", "id": "APP-1",
                                              "request_sha256": digest(self.request)}, now=NOW)
        self.assertTrue(self.evaluate(approvals=[proof])["allowed"])
        self.request["paths"] = ["governance/other.json"]
        self.assertFalse(self.evaluate(approvals=[proof])["allowed"])

    def test_protected_approval_signer_requires_a_scoped_approval_grant(self):
        self.request["paths"] = ["governance/policy.json"]
        proof = self.authority.sign("owner", {**BINDING, "kind": "authorization", "id": "APP-scoped",
                                              "request_sha256": digest(self.request)}, now=NOW)
        index = next(i for i, grant in enumerate(self.policy["grants"])
                     if "approve_protected_change" in grant["actions"])
        valid_grant = self.policy["grants"].pop(index)
        result = self.evaluate(approvals=[proof])
        self.assertFalse(result["allowed"])
        self.assertIn("scoped approve_protected_change grant", result["reasons"][0])
        self.policy["grants"].insert(index, valid_grant)
        self.assertTrue(self.evaluate(approvals=[proof])["allowed"])
        for key, value in [("actions", ["waive"]), ("targets", ["other"]),
                           ("paths", ["src/*"]), ("record_ids", ["CON-other"]),
                           ("stages", ["merge"]), ("profiles", ["critical"]),
                           ("expires_at", NOW)]:
            with self.subTest(key=key):
                self.policy["grants"][index] = {**valid_grant, key: value}
                result = self.evaluate(approvals=[proof])
                self.assertFalse(result["allowed"])
                self.assertIn("scoped approve_protected_change grant", result["reasons"][0])

    def test_protected_change_requires_explicit_nonempty_implementers(self):
        self.request["paths"] = ["governance/policy.json"]
        for implementers in (None, []):
            with self.subTest(implementers=implementers):
                if implementers is None:
                    self.request.pop("implementers", None)
                else:
                    self.request["implementers"] = implementers
                proof = self.authority.sign("owner", {**BINDING, "kind": "authorization", "id": "APP-unknown",
                                                      "request_sha256": digest(self.request)}, now=NOW)
                result = self.evaluate(approvals=[proof])
                self.assertFalse(result["allowed"])
                self.assertIn("protected change implementers", result["reasons"][0])

    def test_protected_request_actor_cannot_approve_itself(self):
        self.request.update(actor="owner", paths=["governance/policy.json"], implementers=["worker"])
        self.policy["grants"].append({"actor": "owner", "actions": ["implement"], "targets": ["product"],
                                      "paths": ["governance/*"], "record_ids": ["CON-1"]})
        for implementers in (["worker"], [], None):
            with self.subTest(implementers=implementers):
                if implementers is None:
                    self.request.pop("implementers", None)
                else:
                    self.request["implementers"] = implementers
                proof = self.authority.sign("owner", {**BINDING, "kind": "authorization", "id": "APP-self",
                                                      "request_sha256": digest(self.request)}, now=NOW)
                result = self.evaluate(approvals=[proof])
                self.assertFalse(result["allowed"])
                self.assertIn("request actor cannot approve" if implementers else "protected change implementers",
                              result["reasons"][0])

    def test_protected_approval_grant_expiry_bounds_and_revokes_the_decision(self):
        self.request["paths"] = ["governance/policy.json"]
        grant = next(g for g in self.policy["grants"] if "approve_protected_change" in g["actions"])
        grant["expires_at"] = "2026-12-10T00:05:00Z"
        proof = self.authority.sign("owner", {**BINDING, "kind": "authorization", "id": "APP-expiry",
                                              "request_sha256": digest(self.request)}, now=NOW)
        engine = PolicyEngine(self.policy, self.authority)
        result = engine.evaluate(self.request, now=NOW, approvals=[proof])
        self.assertTrue(result["allowed"])
        self.assertEqual(result["valid_until"], "2026-12-10T00:05:00+00:00")
        result = engine.evaluate(self.request, now=grant["expires_at"], approvals=[proof])
        self.assertFalse(result["allowed"])
        self.assertIn("scoped approve_protected_change grant", result["reasons"][0])

    def test_mandatory_gate_needs_signed_runner_result(self):
        self.request["stage"] = "merge"
        self.request["source_sha256"] = "b" * 64
        self.request["gates"] = {"CHK-1": "pass"}
        self.assertFalse(self.evaluate()["allowed"])
        proof = self.authority.sign("runner", {**BINDING, "kind": "verification", "id": "CHK-1", "stage": "merge",
                                              "observation": {"status": "pass"}, "source_sha256": "b" * 64}, now=NOW)
        self.request["gate_receipts"] = [proof]
        self.assertTrue(self.evaluate()["allowed"])
        self.request["gate_receipts"][0]["payload"]["observation"]["status"] = "failed"
        self.assertFalse(self.evaluate()["allowed"])

    def test_waiver_is_bounded_not_test_pass(self):
        result = self.evaluate(waivers=[self.waiver()])
        self.assertTrue(result["allowed"])
        self.assertEqual(result["accepted_waiver_ids"], ["W-1"])
        self.assertFalse(result["waiver_is_test_pass"])
        self.assertFalse(result["program_completion_authorized"])
        for field, value in [("scope", ["src/other.py"]), ("record_ids", ["CON-2"]),
                             ("expires_at", NOW), ("category", "secret_exposure"),
                             ("profile", "critical"), ("target_stage", "merge")]:
            with self.subTest(field=field):
                self.assertFalse(self.evaluate(waivers=[self.waiver(**{field: value})])["allowed"])

    def test_cumulative_debt_budget_and_duplicate_waiver_ids(self):
        self.assertTrue(self.evaluate(active_debt=[self.waiver(scope=["src/other.py"])], waivers=[self.waiver("W-2")])["allowed"])
        self.assertFalse(self.evaluate(active_debt=[self.waiver(risk=4)], waivers=[self.waiver("W-2", risk=3)])["allowed"])
        self.assertFalse(self.evaluate(active_debt=[self.waiver()], waivers=[self.waiver()])["allowed"])

    def test_self_review_and_nonwaivable_conditions_block(self):
        self.request.update(actor="reviewer", action="review", implementers=["reviewer"])
        self.assertFalse(self.evaluate()["allowed"])
        self.request.update(actor="worker", action="implement", implementers=["worker"], unresolved_conditions=["secret_exposure"])
        self.assertFalse(self.evaluate()["allowed"])

    def test_independent_actions_require_known_implementers_even_for_unprotected_paths(self):
        for action, actor in [("accept", "reviewer"), ("review", "reviewer"), ("waive", "owner"),
                              ("change_policy", "owner"), ("change_oracle", "owner")]:
            self.request.update(action=action, actor=actor)
            self.policy["grants"].append({"actor": actor, "actions": [action], "targets": ["product"],
                                          "paths": ["src/*"], "record_ids": ["CON-1"]})
            for implementers in (None, [], ["worker"]):
                with self.subTest(action=action, implementers=implementers):
                    if implementers is None:
                        self.request.pop("implementers", None)
                    else:
                        self.request["implementers"] = implementers
                    result = self.evaluate()
                    self.assertEqual(result["allowed"], bool(implementers))
                    if not implementers:
                        self.assertIn("independent action implementers", result["reasons"][0])

    def test_waivers_and_active_debt_require_known_implementers(self):
        proof = self.waiver()
        for argument in ("waivers", "active_debt"):
            for implementers in (None, [], ["worker"]):
                with self.subTest(argument=argument, implementers=implementers):
                    if implementers is None:
                        self.request.pop("implementers", None)
                    else:
                        self.request["implementers"] = implementers
                    result = self.evaluate(**{argument: [proof]})
                    self.assertEqual(result["allowed"], bool(implementers))
                    if not implementers:
                        self.assertIn("waiver implementers", result["reasons"][0])

    def test_ordinary_implementation_does_not_claim_independence(self):
        self.request.pop("implementers")
        self.assertTrue(self.evaluate()["allowed"])
        self.request["implementers"] = []
        self.assertTrue(self.evaluate()["allowed"])

    def test_unknown_stage_and_grant_stage_profile_downgrade_cannot_bypass_gates(self):
        self.request["stage"] = "not-declared"
        self.assertFalse(self.evaluate()["allowed"])
        self.policy["grants"][0]["stages"] = ["merge"]
        self.request["stage"] = "local"
        self.assertFalse(self.evaluate()["allowed"])
        self.request["stage"] = "merge"
        self.policy["profiles"]["prototype"] = {"allow_deferred": []}
        self.request["profile"] = "prototype"
        self.assertFalse(self.evaluate()["allowed"])

    def test_principal_target_scope_cannot_be_broadened_by_action_grant(self):
        self.request.update(actor="restricted", action="review")
        self.policy["grants"].append({"actor": "restricted", "actions": ["review"], "targets": ["*"],
                                      "paths": ["*"], "record_ids": ["*"]})
        self.assertFalse(self.evaluate()["allowed"])

    def test_waiver_binds_current_source_for_new_and_existing_debt(self):
        self.request["source_sha256"] = "b" * 64
        current = self.waiver(source_sha256="b" * 64)
        self.assertTrue(self.evaluate(waivers=[current])["allowed"])
        for waiver in [self.waiver(), self.waiver(source_sha256="c" * 64)]:
            for argument in ("waivers", "active_debt"):
                with self.subTest(argument=argument, source=waiver["payload"].get("source_sha256")):
                    result = self.evaluate(**{argument: [waiver]})
                    self.assertFalse(result["allowed"])
                    self.assertIn("source_sha256", result["reasons"][0])

    def test_waiver_signer_requires_independent_scoped_action_grant(self):
        proof = self.waiver()
        self.assertTrue(self.evaluate(waivers=[proof])["allowed"])
        valid_grant = deepcopy(self.policy["grants"][-1])
        for key, value in [("actions", ["change_policy"]), ("targets", ["other"]),
                           ("paths", ["other/*"]), ("record_ids", ["CON-other"]),
                           ("stages", ["merge"]), ("profiles", ["critical"]),
                           ("expires_at", NOW)]:
            with self.subTest(key=key):
                self.policy["grants"][-1] = {**valid_grant, key: value}
                decision = self.evaluate(waivers=[proof])
                self.assertFalse(decision["allowed"])
                self.assertIn("scoped waive grant", decision["reasons"][0])
        self.policy["grants"][-1] = valid_grant
        self.request["implementers"].append("owner")
        result = self.evaluate(waivers=[proof])
        self.assertFalse(result["allowed"])
        self.assertIn("self acceptance", result["reasons"][0])

    def test_active_debt_counts_across_own_valid_profiles_and_stages(self):
        self.policy["profiles"]["prototype"] = {"allow_deferred": ["technical_debt"]}
        self.policy["grants"][-1]["profiles"].append("prototype")
        old = self.waiver("W-old", profile="prototype", target_stage="merge", scope=["src/other.py"])
        result = self.evaluate(active_debt=[old], waivers=[self.waiver()])
        self.assertTrue(result["allowed"])
        self.assertEqual(result["accepted_waiver_ids"], ["W-1"])
        too_much = self.waiver("W-old", risk=4, profile="prototype", target_stage="merge", scope=["src/other.py"])
        result = self.evaluate(active_debt=[too_much], waivers=[self.waiver()])
        self.assertFalse(result["allowed"])
        self.assertIn("cumulative debt", result["reasons"][0])
        for changes in [{"profile": "unknown"}, {"target_stage": "unknown"}, {"profile": "critical"}]:
            with self.subTest(changes=changes):
                self.assertFalse(self.evaluate(active_debt=[self.waiver(**changes)])["allowed"])
        self.policy["grants"][-1]["profiles"] = ["standard"]
        self.assertFalse(self.evaluate(active_debt=[old], waivers=[self.waiver()])["allowed"])

    def test_host_callback_forwards_exact_bound_protected_approval(self):
        self.request["paths"] = ["governance/policy.json"]
        engine = PolicyEngine(self.policy, self.authority)
        self.assertFalse(engine.evaluate_host_action(self.request, NOW)["allowed"])
        proof = self.authority.sign("owner", {**BINDING, "kind": "authorization", "id": "APP-host",
                                              "request_sha256": digest(self.request)}, now=NOW)
        self.request["approvals"] = [proof]
        self.assertTrue(engine.evaluate_host_action(self.request, NOW)["allowed"])
        self.request["paths"] = ["governance/other.json"]
        self.assertFalse(engine.evaluate_host_action(self.request, NOW)["allowed"])
        self.assertFalse(engine.evaluate_host_action(None, NOW)["allowed"])

    def test_decision_exposes_earliest_authority_and_evidence_recheck(self):
        self.assertIsNone(self.evaluate()["valid_until"])
        self.policy["grants"][0]["expires_at"] = "2026-12-10T00:10:00Z"
        self.policy["grants"][-1]["expires_at"] = "2026-12-10T00:05:00Z"
        self.assertEqual(self.evaluate()["valid_until"], "2026-12-10T00:10:00+00:00")
        self.assertEqual(self.evaluate(waivers=[self.waiver()])["valid_until"], "2026-12-10T00:05:00+00:00")
        earlier = self.waiver(expires_at="2026-12-10T00:01:00Z")
        self.assertEqual(self.evaluate(waivers=[earlier])["valid_until"], "2026-12-10T00:01:00+00:00")
        self.request.update(stage="merge", source_sha256="b" * 64)
        gate = self.authority.sign("runner", {**BINDING, "kind": "verification", "id": "CHK-1",
            "stage": "merge", "source_sha256": "b" * 64, "observation": {"status": "pass"}}, now=NOW, ttl_s=30)
        self.request["gate_receipts"] = [gate]
        self.assertEqual(self.evaluate()["valid_until"], "2026-12-10T00:00:30+00:00")


if __name__ == "__main__":
    unittest.main()
