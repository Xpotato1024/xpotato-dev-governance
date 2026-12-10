from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from devgov.norms import (norm_acceptance_binding, norm_definition_sha256,
                         norm_inventory, norm_scope_sha256)
from devgov.policy import EvidenceAuthority, PolicyEngine


ROOT = Path(__file__).resolve().parents[1]
NOW = "2026-12-10T00:00:00Z"
BINDING = {"project_id": "norm-fixture", "target_id": "product", "revision": "candidate-1", "snapshot": "policy-1"}


class NormTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.authority = EvidenceAuthority.create(self.root / "trust", BINDING["project_id"], {
            "worker": {"roles": ["worker", "independent_reviewer"]},
            "reviewer": {"roles": ["independent_reviewer"]}, "runner": {"roles": ["runner"]},
            "release": {"roles": ["release_authority"]}, "owner": {"roles": ["governance_owner"]}})
        scope = {"targets": ["product"], "paths": ["docs/*", "src/*", "governance/*"],
                 "record_ids": ["*"], "stages": ["local", "pr", "release"], "profiles": ["standard"]}
        self.policy = {"schema_version": 1, "project_id": BINDING["project_id"], "snapshot": BINDING["snapshot"],
            "grants": [{**scope, "actor": "release", "actions": ["release"]},
                       {**scope, "actor": "reviewer", "actions": ["accept"]},
                       {**scope, "actor": "worker", "actions": ["accept"]}],
            "protected_paths": ["governance/*"],
            "required_gates": {"local": [], "pr": ["docs-check"], "release": ["docs-check"]},
            "profiles": {"standard": {"allow_deferred": []}},
            "nonwaivable": ["missing_required_independent_acceptance"],
            "debt_budget": {"max_open": 0, "max_risk": 0},
            "norms": {
                "public-guide": {"statement": "A new reader can use the public guide without development history.",
                    "source_ref": "framework#/documentation", "mode": "hybrid", "check_ids": ["docs-check"],
                    "criteria": [{"id": "first-use", "statement": "Complete the published first-use path.",
                                  "languages": ["en", "ja"]},
                                 {"id": "meaning", "statement": "Explain what a passing check does and does not mean.",
                                  "languages": ["en", "ja"]}]},
                "future-norm": {"statement": "A declared unimplemented optional norm.", "source_ref": "external:future",
                    "mode": "unmapped", "check_ids": [], "criteria": []}},
            "required_norms": {"local": [], "pr": ["public-guide"], "release": ["public-guide"]}}
        self.request = {**BINDING, "actor": "release", "action": "release", "stage": "release", "profile": "standard",
            "source_sha256": "b" * 64, "paths": ["docs/README.md", "docs/ja/README.md"],
            "record_ids": ["public-guide"], "implementers": ["worker"]}

    def acceptance(self, criterion="first-use", actor="reviewer", now=NOW, ttl_s=3600, **changes):
        payload = {**norm_acceptance_binding(self.policy, self.request, "public-guide", criterion),
                   "status": "accepted", "evidence_ref": "host-evidence:reader-session", "evidence_sha256": "c" * 64,
                   **changes}
        return self.authority.sign(actor, payload, now=now, ttl_s=ttl_s)

    def gate(self, status="pass", now=NOW):
        return self.authority.sign("runner", {**BINDING, "kind": "verification", "id": "docs-check",
            "stage": self.request["stage"], "source_sha256": self.request["source_sha256"],
            "observation": {"status": status}}, now=now)

    def complete(self, now=NOW):
        self.request["gate_receipts"] = [self.gate(now=now)]
        self.request["acceptance_receipts"] = [self.acceptance(criterion, now=now) for criterion in ("first-use", "meaning")]

    def evaluate(self, now=NOW, host=False):
        engine = PolicyEngine(self.policy, self.authority)
        return (engine.evaluate_host_action if host else engine.evaluate)(self.request, now=now)

    def assert_blocked(self, fragment, **kwargs):
        result = self.evaluate(**kwargs)
        self.assertFalse(result["allowed"], result)
        self.assertIn(fragment, " ".join(result["reasons"]))
        self.assertIsNone(result["valid_until"])
        return result

    def test_legacy_policy_explicitly_has_no_norm_coverage(self):
        self.policy.pop("norms")
        self.policy.pop("required_norms")
        self.request["gate_receipts"] = [self.gate()]
        result = self.evaluate()
        self.assertTrue(result["allowed"])
        self.assertEqual(result["norm_assessment"]["status"], "not_configured")
        self.assertEqual(norm_inventory(self.policy)["coverage_claim"], "none")
        self.request["acceptance_receipts"] = [{"verified": True}]
        self.assert_blocked("require configured norms")

    def test_inventory_is_explicit_and_does_not_accept_evidence(self):
        inventory = norm_inventory(self.policy)
        self.assertEqual(inventory["status"], "configured")
        self.assertEqual(inventory["coverage_claim"], "declared_norms_only")
        self.assertEqual(inventory["norms"]["future-norm"]["required_stages"], [])
        self.assertEqual(inventory["norms"]["public-guide"]["required_stages"], ["pr", "release"])
        self.assertEqual(inventory["norms"]["public-guide"]["definition_sha256"],
                         norm_definition_sha256(self.policy, "public-guide"))
        inventory["norms"]["public-guide"]["criteria"].clear()
        self.assertEqual(len(self.policy["norms"]["public-guide"]["criteria"]), 2)

    def test_strict_schema_cannot_downgrade_a_malformed_configuration_to_legacy(self):
        mutations = [
            lambda p: p.pop("required_norms"), lambda p: p.pop("norms"),
            lambda p: p["required_norms"].pop("local"),
            lambda p: p["required_norms"].update(unknown=[]),
            lambda p: p["required_norms"].update(release=["unknown"]),
            lambda p: p["required_norms"].update(release=["public-guide", "public-guide"]),
            lambda p: p["norms"]["public-guide"].update(mode="optional"),
            lambda p: p["norms"]["public-guide"].update(priority=1),
            lambda p: p["norms"]["public-guide"].update(check_ids=["unknown-check"]),
            lambda p: p["norms"]["public-guide"].update(mode="mechanical"),
            lambda p: p["norms"]["public-guide"].update(criteria=[]),
            lambda p: p["norms"]["public-guide"]["criteria"][0].update(languages=[]),
            lambda p: p["norms"]["public-guide"]["criteria"][0].update(languages=["ja", "ja"]),
            lambda p: p["norms"]["public-guide"]["criteria"][0].update(languages=["invalid language"]),
            lambda p: p["norms"]["public-guide"]["criteria"][0].update(accepted=True),
            lambda p: p["norms"]["public-guide"]["criteria"][1].update(id="first-use"),
        ]
        for index, mutate in enumerate(mutations):
            policy = deepcopy(self.policy)
            mutate(policy)
            with self.subTest(case=index), self.assertRaises(ValueError):
                PolicyEngine(policy, self.authority)

    def test_missing_independent_criteria_blocks_actual_host_action_despite_passing_checks(self):
        self.request["gate_receipts"] = [self.gate()]
        result = self.assert_blocked("missing independent norm acceptance", host=True)
        criteria = result["norm_assessment"]["norms"]["public-guide"]["criteria"]
        self.assertEqual({key: row["status"] for key, row in criteria.items()},
                         {"first-use": "missing", "meaning": "missing"})
        self.request["acceptance_receipts"] = [self.acceptance()]
        self.assert_blocked("public-guide/meaning", host=True)
        self.request["acceptance_receipts"].append(self.acceptance("meaning"))
        result = self.evaluate(host=True)
        self.assertTrue(result["allowed"], result)
        self.assertEqual(result["norm_assessment"]["status"], "pass")
        self.assertFalse(result["program_completion_authorized"])

    def test_mechanical_and_independent_requirements_are_both_mandatory(self):
        self.complete()
        self.request["gate_receipts"] = [self.gate("failed")]
        self.assert_blocked("failed norm check")
        self.request["gate_receipts"] = []
        self.assert_blocked("missing or failed norm check")
        self.request["gate_receipts"] = [self.gate()]
        self.assertTrue(self.evaluate()["allowed"])

    def test_required_unmapped_norm_blocks_but_optional_unmapped_norm_does_not(self):
        self.complete()
        self.assertTrue(self.evaluate()["allowed"])
        self.policy["required_norms"]["release"].append("future-norm")
        result = self.assert_blocked("no enforcement mapping")
        self.assertEqual(result["norm_assessment"]["norms"]["future-norm"]["status"], "unmapped")

    def test_mechanical_and_independent_modes_and_explicit_empty_stage(self):
        norm = self.policy["norms"]["public-guide"]
        criteria = norm.pop("criteria")
        norm.update(mode="mechanical", criteria=[])
        self.request["gate_receipts"] = [self.gate()]
        self.assertTrue(self.evaluate()["allowed"])
        norm.update(mode="independent", check_ids=[], criteria=criteria)
        self.complete()
        self.assertTrue(self.evaluate()["allowed"])
        self.request["stage"] = "local"
        self.request["gate_receipts"] = []
        self.assert_blocked("unexpected norm acceptance criterion")
        self.request["acceptance_receipts"] = []
        result = self.evaluate()
        self.assertTrue(result["allowed"])
        self.assertEqual(result["norm_assessment"]["required_norm_ids"], [])

    def test_source_and_nonempty_complete_implementers_are_required_for_release(self):
        self.complete()
        for key, value in [("source_sha256", None), ("source_sha256", "HEAD"),
                           ("implementers", None), ("implementers", []), ("implementers", ["worker", "worker"])]:
            before = self.request[key]
            self.request[key] = value
            with self.subTest(key=key, value=value):
                self.assertFalse(self.evaluate()["allowed"])
            self.request[key] = before
        self.request.pop("implementers")
        self.assert_blocked("norm implementers")

    def test_self_review_and_changed_implementer_set_cannot_reuse_acceptance(self):
        self.complete()
        self.request["acceptance_receipts"][0] = self.acceptance(actor="worker")
        self.assert_blocked("self acceptance")
        self.complete()
        self.request["implementers"].append("owner")
        self.assert_blocked("implementers_sha256")
        self.complete()
        self.request["implementers"] = ["worker"]
        self.assert_blocked("implementers_sha256")

    def test_receipts_bind_full_source_scope_stage_action_and_definition(self):
        self.complete()
        mutations = [
            ("source_sha256", "d" * 64, "source_sha256"),
            ("paths", ["docs/other.md"], "scope_sha256"),
            ("record_ids", ["other"], "scope_sha256"),
            ("stage", "pr", "stage"),
            ("action", "implement", "action"),
        ]
        self.policy["grants"][0]["actions"].append("implement")
        for key, value, reason in mutations:
            original = self.request[key]
            self.request[key] = value
            # Keep the independent receipt old while satisfying the current mechanical check.
            self.request["gate_receipts"] = [self.gate()]
            with self.subTest(key=key):
                self.assert_blocked(reason)
            self.request[key] = original
        self.request["gate_receipts"] = [self.gate()]
        self.policy["norms"]["public-guide"]["statement"] += " Additional required behavior."
        self.assert_blocked("norm_sha256")

    def test_receipts_bind_criterion_text_and_exact_languages(self):
        for key, value in [("statement", "A changed acceptance criterion."), ("languages", ["en"])]:
            self.complete()
            criterion = self.policy["norms"]["public-guide"]["criteria"][0]
            original = criterion[key]
            criterion[key] = value
            with self.subTest(key=key):
                self.assert_blocked("norm_sha256")
            criterion[key] = original
        self.complete()
        self.request["acceptance_receipts"][0] = self.acceptance(languages=["en"])
        self.assert_blocked("languages")

    def test_sorted_request_scope_is_order_independent_and_has_no_path_only_reuse(self):
        self.complete()
        before = norm_scope_sha256(self.request)
        self.request["paths"].reverse()
        self.assertEqual(norm_scope_sha256(self.request), before)
        self.assertTrue(self.evaluate()["allowed"])
        self.request["source_sha256"] = "f" * 64
        self.request["gate_receipts"] = [self.gate()]
        self.assert_blocked("source_sha256")

    def test_missing_duplicate_unknown_unsigned_and_rejected_receipts_block(self):
        mutations = [
            (lambda rs: rs.append(deepcopy(rs[0])), "duplicate"),
            (lambda rs: rs.append({"payload": {"norm_id": "unknown", "criterion_id": "first-use"}}), "unknown"),
            (lambda rs: rs.__setitem__(0, {"verified": True}), "invalid norm acceptance envelope"),
            (lambda rs: rs.__setitem__(0, self.acceptance(status="rejected")), "status"),
        ]
        for mutate, reason in mutations:
            self.complete()
            mutate(self.request["acceptance_receipts"])
            with self.subTest(reason=reason):
                self.assert_blocked(reason)
        self.request["acceptance_receipts"] = {"first-use": True}
        self.assert_blocked("must be an array")

    def test_tampering_expiry_future_receipts_and_revocation_block(self):
        self.complete()
        self.request["acceptance_receipts"][0]["payload"]["evidence_ref"] = "other"
        self.assert_blocked("signature")
        self.complete()
        self.assert_blocked("expired or future", now="2026-12-10T01:00:00Z")
        self.assert_blocked("expired or future", now="2026-12-09T23:59:59Z")
        self.complete()
        trust = self.authority.root / "trust.json"
        document = json.loads(trust.read_text())
        document["principals"]["reviewer"]["active"] = False
        trust.write_text(json.dumps(document))
        self.assert_blocked("revoked")

    def test_evidence_reference_and_digest_are_required_in_signed_payload(self):
        payload = {**norm_acceptance_binding(self.policy, self.request, "public-guide", "first-use"),
                   "status": "accepted", "evidence_ref": "host:session", "evidence_sha256": "c" * 64}
        for field, value in [("evidence_ref", ""), ("evidence_sha256", "not-a-digest"), ("evidence_sha256", None)]:
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                self.authority.sign("reviewer", {**payload, field: value}, now=NOW)
        for field in ("evidence_ref", "evidence_sha256"):
            missing = {key: value for key, value in payload.items() if key != field}
            with self.subTest(missing=field), self.assertRaises(ValueError):
                self.authority.sign("reviewer", missing, now=NOW)
        with self.assertRaisesRegex(ValueError, "cannot issue"):
            self.authority.sign("runner", payload, now=NOW)

    def test_reviewer_grant_scope_and_expiry_remain_mandatory(self):
        self.complete()
        original = deepcopy(self.policy["grants"][1])
        for key, value in [("actions", ["review"]), ("targets", ["other"]), ("paths", ["src/*"]),
                           ("record_ids", ["other"]), ("stages", ["local"]), ("profiles", ["other"]),
                           ("expires_at", NOW)]:
            self.policy["grants"][1] = {**original, key: value}
            with self.subTest(key=key):
                self.assert_blocked("scoped accept grant")
        self.policy["grants"][1] = {**original, "expires_at": "2026-12-10T00:10:00Z"}
        result = self.evaluate()
        self.assertTrue(result["allowed"])
        self.assertEqual(result["valid_until"], "2026-12-10T00:10:00+00:00")
        self.policy["grants"][1] = original
        self.request["acceptance_receipts"][0] = self.acceptance(ttl_s=60)
        self.assertEqual(self.evaluate()["valid_until"], "2026-12-10T00:01:00+00:00")

    def test_other_authority_and_nonwaivable_gates_are_not_bypassed(self):
        self.complete()
        self.request["unresolved_conditions"] = ["missing_required_independent_acceptance"]
        self.assert_blocked("nonwaivable")
        self.request.pop("unresolved_conditions")
        self.request["paths"] = ["governance/policy.json"]
        self.complete()
        self.assert_blocked("independent bound approval")
        self.request["paths"] = ["docs/README.md"]
        self.complete()
        self.policy["grants"][0]["actions"] = []
        self.assert_blocked("no scoped action grant")

    def test_policy_check_cli_denies_missing_and_accepts_bound_receipts(self):
        self.complete(now=None)
        policy_path, request_path = self.root / "policy.json", self.root / "request.json"
        policy_path.write_text(json.dumps(self.policy))
        accepted = self.request.pop("acceptance_receipts")
        command = [sys.executable, "-m", "devgov", "--root", str(ROOT), "policy-check", "--policy", str(policy_path),
                   "--request", str(request_path), "--trust-dir", str(self.authority.root)]
        for receipts, code in [([], 1), (accepted, 0)]:
            self.request["acceptance_receipts"] = receipts
            request_path.write_text(json.dumps(self.request))
            result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, code, result.stdout + result.stderr)
            value = json.loads(result.stdout)
            self.assertEqual(value["allowed"], code == 0)
            self.assertEqual(value["norm_assessment"]["status"], "pass" if code == 0 else "blocked")
            self.assertFalse(value["program_completion_authorized"])

    def test_norms_cli_lists_coverage_without_access_to_trust_keys(self):
        policy_path = self.root / "policy.json"
        policy_path.write_text(json.dumps(self.policy))
        result = subprocess.run([sys.executable, "-m", "devgov", "--root", str(ROOT),
            "norms", "--policy", str(policy_path)], cwd=ROOT, capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        value = json.loads(result.stdout)
        self.assertEqual(value["status"], "configured")
        self.assertFalse(value["permission_granted"])
        self.assertFalse(value["program_completion_authorized"])
        self.assertEqual(value["norms"]["public-guide"]["mode"], "hybrid")


class NormAdapterTests(unittest.TestCase):
    """Real host adapters must carry receipts to the actual PolicyEngine."""

    def configure(self, policy):
        policy["norms"] = {"preflight": {
            "statement": "An independent reviewer accepts the scoped action's prerequisites.",
            "source_ref": "host:preflight", "mode": "independent", "check_ids": [],
            "criteria": [{"id": "ready", "statement": "Review the prerequisites for this source and scope.",
                          "languages": ["en"]}]}}
        policy["required_norms"] = {stage: ["preflight"] for stage in policy["required_gates"]}
        for grant in policy["grants"]:
            if grant["actor"] == "reviewer" and "accept" not in grant["actions"]:
                grant["actions"].append("accept")

    def receipt(self, policy, authority, request, now=None, **changes):
        payload = {**norm_acceptance_binding(policy, request, "preflight", "ready"),
                   "status": "accepted", "evidence_ref": "fixture:review", "evidence_sha256": "c" * 64,
                   **changes}
        return authority.sign("reviewer", payload, now=now)

    def test_actual_local_claim_and_live_recheck_preserve_independent_acceptance(self):
        from test_production_host import journey
        from devgov.host import LocalHost
        with tempfile.TemporaryDirectory() as temporary:
            registry, control, _, problem, authority = journey.prepare(Path(temporary))
            policy = json.loads((control / "policy.json").read_text())
            self.configure(policy)
            engine = PolicyEngine(policy, authority)
            host = LocalHost(registry, control / "norm-host.sqlite", authority.verify_receipt,
                             authorize_action=engine.evaluate_host_action, project_id=registry.project["id"])
            self.addCleanup(host.close)
            host.initialize("product", problem["orders"][0]["revision"], ["worker"], NOW)
            work = host.sync("product", NOW)["dispatchable"][0]
            row, state = host._target("product")
            scope = {"paths": ["calculation.py"], "record_ids": ["REQ-PROJECT"],
                     "risk_profile": "standard", "stage": "local"}
            request = host._authorization_request(row, state, work, "worker", scope)
            self.assertIsNone(host.claim("product", "worker", now=NOW, scope=scope, work_id=work["work_id"]))
            scope["acceptance_receipts"] = [self.receipt(policy, authority, request, NOW, source_sha256="f" * 64)]
            self.assertIsNone(host.claim("product", "worker", now=NOW, scope=scope, work_id=work["work_id"]))
            scope["acceptance_receipts"] = [self.receipt(policy, authority, request, NOW)]
            claim = host.claim("product", "worker", now=NOW, scope=scope, work_id=work["work_id"])
            self.assertIsNotNone(claim)
            self.assertEqual(json.loads(claim["authorization"])["acceptance_receipts"], scope["acceptance_receipts"])
            self.assertEqual(host.heartbeat(claim, now=NOW)["status"], "running")
            trust = authority.root / "trust.json"
            config = json.loads(trust.read_text())
            config["principals"]["reviewer"]["active"] = False
            trust.write_text(json.dumps(config))
            with self.assertRaisesRegex(ValueError, "revoked"):
                host.heartbeat(claim, now=NOW)

    def test_finding_deferral_forwards_acceptance_embedded_in_signed_waiver(self):
        from test_host import HostTests
        fixture = HostTests("test_signed_reviewer_cannot_defer_without_governance_evidence_or_permission")
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        authority, old_engine = fixture.deferral_policy()
        policy = deepcopy(old_engine.policy)
        self.configure(policy)
        engine = PolicyEngine(policy, authority)
        fixture.host.authorize_action = engine.evaluate_host_action
        fixture.host.authorize_deferral = engine.evaluate
        fixture.finding()
        request = {"project_id": fixture.host.project_id, "target_id": "product", "revision": "candidate-1",
                   "snapshot": fixture.registry.snapshot, "source_sha256": fixture.host.current_source(),
                   "actor": "planner", "action": "waive", "stage": "local", "profile": "standard",
                   "paths": ["src/app.py"], "record_ids": ["CON-001"], "implementers": ["worker"]}
        with self.assertRaisesRegex(ValueError, "missing independent norm acceptance"):
            fixture.host.ingest("product", fixture.deferral(authority), NOW)
        stale = self.receipt(policy, authority, request, NOW, source_sha256="f" * 64)
        with self.assertRaisesRegex(ValueError, "source_sha256"):
            fixture.host.ingest("product", fixture.deferral(authority, acceptance_receipts=[stale]), NOW)
        receipt = self.receipt(policy, authority, request, NOW)
        report = fixture.host.ingest("product", fixture.deferral(authority, acceptance_receipts=[receipt]), NOW)
        self.assertEqual(report["active_debt"]["count"], 1)
        self.assertEqual(fixture.host.observations("product")["findings"][0]["disposition"], "deferred")
        self.assertFalse(report["program_completion_authorized"])

    def test_actual_production_dispatch_blocks_missing_stale_and_runs_with_valid_receipts(self):
        from test_production_host import journey
        from devgov.core import canonical
        from devgov.production import ProductionStore
        from devgov.production_host import ProductionExecutor
        from devgov.scheduling import build_schedule
        for scenario in ("missing", "stale", "valid"):
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as temporary:
                registry, control, database, problem, authority = journey.prepare(Path(temporary))
                policy_path, config_path = control / "policy.json", control / "config.json"
                policy, config = json.loads(policy_path.read_text()), json.loads(config_path.read_text())
                self.configure(policy)
                policy_path.write_bytes(canonical(policy))
                order = problem["orders"][0]
                request = {"project_id": registry.project["id"], "target_id": "product", "revision": order["revision"],
                           "snapshot": registry.snapshot, "source_sha256": order["source_sha256"], "stage": "local",
                           "action": "execute", "actor": "worker", "profile": "standard", "implementers": ["worker"],
                           "paths": ["calculation.py"], "record_ids": ["REQ-PROJECT"]}
                if scenario != "missing":
                    changes = {"source_sha256": "f" * 64} if scenario == "stale" else {}
                    config["profiles"]["check"]["acceptance_receipts"] = [self.receipt(policy, authority, request, **changes)]
                    config_path.write_bytes(canonical(config))
                with ProductionStore(database) as store:
                    store.import_problem(problem)
                    store.commit_plan("fixture", build_schedule(store.snapshot("fixture")), expected_version=store.version("fixture"))
                result = ProductionExecutor(registry, database, config_path, policy_path, authority.root).run_operation("fixture", "A")
                self.assertEqual(result["executed"], scenario == "valid", result)
                with ProductionStore(database) as store:
                    self.assertEqual(len(store.attempts("fixture")), 1 if scenario == "valid" else 0)
                if scenario == "valid":
                    self.assertEqual(result["result"]["status"], "pass")
                    task = json.loads((Path(result["result"]["output_dir"]) / "task.json").read_text())
                    self.assertEqual(task["authorization"]["acceptance_receipts"], config["profiles"]["check"]["acceptance_receipts"])
                else:
                    self.assertIn("missing independent norm acceptance" if scenario == "missing" else "source_sha256",
                                  result["claim"]["reason"])

    def test_qualified_model_profile_preserves_receipts_through_actual_host_execution(self):
        from test_execution import QualifiedExecutionTests
        from devgov.verification import source_snapshot
        fixture = QualifiedExecutionTests("test_host_executes_qualified_real_model_and_queues_independent_review")
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.configure(fixture.policy)
        fixture.engine = PolicyEngine(fixture.policy, fixture.authority)
        profile = fixture.profile(code="import json,sys; json.load(sys.stdin); print('fixture output')")
        config = fixture.config(profiles=[profile])
        host, resolver = fixture.host(config)
        self.assertFalse(host.run_once("product", config["phases"], now=fixture.now)["executed"])
        request = {"project_id": fixture.registry.project["id"], "target_id": "product", "revision": fixture.revision,
                   "snapshot": fixture.registry.snapshot, "source_sha256": source_snapshot(fixture.root)["source_sha256"],
                   "stage": "local", "action": "execute", "actor": "worker", "profile": "standard",
                   "implementers": ["worker"], "paths": ["src/app.py"], "record_ids": ["REQ-PROJECT"]}
        receipt = self.receipt(fixture.policy, fixture.authority, request, fixture.now)
        resolver.config["phases"]["implement"]["acceptance_receipts"] = [receipt]
        result = host.run_once("product", config["phases"], now=fixture.now)
        self.assertTrue(result["executed"], result)
        self.assertEqual(result["result"]["status"], "pass", result)
        task = json.loads((Path(result["result"]["output_dir"]) / "task.json").read_text())
        self.assertEqual(task["authorization"]["acceptance_receipts"], [receipt])
        self.assertFalse(result["target"]["program_completion_authorized"])


class NormCompletionTests(unittest.TestCase):
    """A signed completion cannot bypass release policy, including on restart."""

    def setUp(self):
        from test_production_host import journey
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.registry, self.control, _, self.problem, self.authority = journey.prepare(Path(self.temp.name))
        self.policy = json.loads((self.control / "policy.json").read_text())
        self.policy["required_gates"]["release"] = ["docs-check"]
        for grant in self.policy["grants"]:
            grant["stages"].append("release")
        self.policy["norms"] = {"public-guide": {
            "statement": "A new reader can use the public guide.", "source_ref": "host:public-guide",
            "mode": "hybrid", "check_ids": ["docs-check"], "criteria": [
                {"id": "reader", "statement": "Complete the reader journey and explain its limits.",
                 "languages": ["en", "ja"]}]}}
        self.policy["required_norms"] = {"local": [], "release": ["public-guide"]}
        self.context = {"stage": "release", "profile": "standard", "paths": ["calculation.py"],
                        "record_ids": ["REQ-PROJECT"]}
        self.engine = PolicyEngine(self.policy, self.authority)
        self.calls = []
        self.host = self.open_host()
        self.addCleanup(lambda: self.host.close())
        self.host.initialize("product", self.problem["orders"][0]["revision"], ["worker"], NOW)

    def authorize(self, request, now):
        self.calls.append(deepcopy(request))
        return self.engine.evaluate_host_action(request, now)

    def open_host(self, *, policy=True, context=True, name="completion.sqlite"):
        from devgov.host import LocalHost
        return LocalHost(self.registry, self.control / name, self.authority.verify_receipt,
                         project_id=self.registry.project["id"], authorize_action=self.authorize if policy else None,
                         completion_contexts={"product": self.context} if context else None)

    def base(self, host=None):
        host = host or self.host
        return {"project_id": self.registry.project["id"], "target_id": "product",
                "revision": self.problem["orders"][0]["revision"], "snapshot": self.registry.snapshot,
                "source_sha256": host.current_source()}

    def ready(self, host=None):
        host = host or self.host
        for obligation in self.registry.continuity["obligations"]:
            receipt = self.authority.sign("reviewer", {**self.base(host), "kind": "obligation", "id": obligation["id"],
                "observation": {"state": "accepted", "receipts": [
                    {"id": row["id"], "status": "pass", "evidence_ref": "fixture:criterion"}
                    for row in obligation["criteria"]]}}, NOW)
            host.ingest("product", receipt, NOW)
        for audit in self.registry.continuity["targets"]["product"]["audit_ids"]:
            receipt = self.authority.sign("reviewer", {**self.base(host), "kind": "audit", "id": audit,
                "observation": {"status": "pass", "evidence_ref": "fixture:audit", "coverage_ref": "fixture:all",
                                "unassessed_scope": []}}, NOW)
            host.ingest("product", receipt, NOW)

    def request(self):
        from devgov.host import completion_context_sha256
        return {**self.base(), **deepcopy(self.context), "actor": "release", "action": "release",
                "implementers": ["worker"], "completion_context_sha256": completion_context_sha256(self.context)}

    def completion(self, *, gate=True, norm=True, norm_ttl=3600, bound=True, host=None, **changes):
        from devgov.continuity import observation_digest
        from devgov.host import completion_context_sha256
        host = host or self.host
        payload = {**self.base(host), "kind": "completion", "id": "product",
                   "observation_digest": observation_digest(host.observations("product"))}
        if bound:
            payload["completion_context_sha256"] = completion_context_sha256(self.context)
        if gate:
            payload["gate_receipts"] = [self.authority.sign("worker", {**self.base(host), "kind": "verification",
                "id": "docs-check", "stage": "release", "observation": {"status": "pass"}}, NOW)]
        if norm:
            payload["acceptance_receipts"] = [self.authority.sign("reviewer", {
                **norm_acceptance_binding(self.engine.policy, self.request(), "public-guide", "reader"),
                "status": "accepted", "evidence_ref": "fixture:reader-review", "evidence_sha256": "c" * 64},
                NOW, ttl_s=norm_ttl)]
        payload.update(changes)
        return self.authority.sign("release", payload, NOW)

    def test_completion_ingest_requires_norms_and_uses_host_scope_even_if_signer_claims_local(self):
        self.ready()
        with self.assertRaisesRegex(ValueError, "context binding"):
            self.host.ingest("product", self.completion(bound=False), NOW)
        with self.assertRaisesRegex(ValueError, "missing independent norm acceptance"):
            self.host.ingest("product", self.completion(norm=False, stage="local", paths=[], record_ids=[]), NOW)
        self.assertEqual(self.calls[-1]["stage"], "release")
        self.assertEqual(self.calls[-1]["paths"], ["calculation.py"])
        self.assertEqual(self.calls[-1]["record_ids"], ["REQ-PROJECT"])
        with self.assertRaisesRegex(ValueError, "failed norm check"):
            self.host.ingest("product", self.completion(gate=False), NOW)
        result = self.host.ingest("product", self.completion(), NOW)
        self.assertTrue(result["program_completion_authorized"])
        self.assertGreaterEqual(len(self.calls), 4)

    def test_completion_dispatch_cannot_select_a_permissive_profile_scope(self):
        self.ready()
        self.assertIsNone(self.host.claim("product", "release", now=NOW, phases=["completion"],
            scope={"stage": "local", "paths": [], "record_ids": []}))
        self.assertEqual(self.calls[-1]["stage"], "release")
        self.assertEqual(self.calls[-1]["paths"], ["calculation.py"])
        evidence = self.completion()["payload"]
        claim = self.host.claim("product", "release", now=NOW, phases=["completion"], scope={
            "stage": "local", "paths": [], "record_ids": [],
            "gate_receipts": evidence["gate_receipts"], "acceptance_receipts": evidence["acceptance_receipts"]})
        self.assertIsNotNone(claim)
        self.assertEqual(json.loads(claim["authorization"])["stage"], "release")
        completed = self.host.finish(claim, {"status": "pass", "receipt": self.completion()}, NOW)
        self.assertTrue(completed["program_completion_authorized"])
        self.assertEqual(completed["completion_policy_mode"], "policy_required")

    def test_norm_expiration_sets_completion_wakeup_and_reopens_the_target(self):
        from devgov.host import later
        self.ready()
        result = self.host.ingest("product", self.completion(norm_ttl=5), NOW)
        self.assertTrue(result["program_completion_authorized"])
        self.assertEqual(result["next_wakeup_at"], later(NOW, 5))
        reopened = self.host.sync("product", later(NOW, 5))
        self.assertFalse(reopened["program_completion_authorized"])
        self.assertTrue(any(work["phase"] == "completion" for work in reopened["dispatchable"]))
        self.assertEqual(self.host.db.execute("SELECT count(*) FROM receipts WHERE kind='completion'").fetchone()[0], 0)

    def test_reviewer_grant_expiration_and_revocation_reopen_completion(self):
        from devgov.host import later
        self.ready()
        grant = next(row for row in self.engine.policy["grants"] if row["actor"] == "reviewer")
        grant["expires_at"] = later(NOW, 5)
        result = self.host.ingest("product", self.completion(), NOW)
        self.assertEqual(result["next_wakeup_at"], later(NOW, 5))
        self.assertFalse(self.host.status("product", later(NOW, 5))["program_completion_authorized"])
        grant.pop("expires_at")
        self.assertTrue(self.host.ingest("product", self.completion(), NOW)["program_completion_authorized"])
        grant["actions"].remove("accept")
        reopened = self.host.sync("product", NOW)
        self.assertFalse(reopened["program_completion_authorized"])
        self.assertTrue(any("scoped accept grant" in event["payload"].get("reason", "")
                            for event in self.host.events("product") if event["kind"] == "receipt_invalidated"))

    def test_changed_norm_definition_context_and_source_invalidate_completion(self):
        self.ready()
        self.host.ingest("product", self.completion(), NOW)
        self.engine.policy["norms"]["public-guide"]["statement"] += " Updated criterion meaning."
        self.assertFalse(self.host.sync("product", NOW)["program_completion_authorized"])
        self.assertTrue(self.host.ingest("product", self.completion(), NOW)["program_completion_authorized"])
        self.host.completion_contexts["product"]["record_ids"].append("additional-scope")
        self.assertFalse(self.host.sync("product", NOW)["program_completion_authorized"])
        self.context = deepcopy(self.host.completion_contexts["product"])
        self.assertTrue(self.host.ingest("product", self.completion(), NOW)["program_completion_authorized"])
        (self.registry.root / "calculation.py").write_text("def add(a, b): return 0\n")
        self.assertFalse(self.host.sync("product", NOW)["program_completion_authorized"])

    def test_policy_requirement_survives_restart_before_first_completion(self):
        self.ready()
        self.assertEqual(self.host.db.execute("SELECT count(*) FROM completion_controls").fetchone()[0], 1)
        self.host.close()
        self.host = self.open_host(policy=False, context=False)
        unmarked = self.completion(gate=False, norm=False, bound=False)
        with self.assertRaisesRegex(ValueError, "configured action authorizer"):
            self.host.ingest("product", unmarked, NOW)
        self.assertFalse(self.host.status("product", NOW)["program_completion_authorized"])

    def test_restart_without_authorizer_or_context_preserves_but_cannot_trust_completion(self):
        self.ready()
        self.host.ingest("product", self.completion(), NOW)
        self.host.close()
        self.host = self.open_host(policy=False, context=False)
        with self.assertRaisesRegex(ValueError, "configured action authorizer"):
            self.host.status("product", NOW)
        self.assertEqual(self.host.db.execute("SELECT count(*) FROM receipts WHERE kind='completion'").fetchone()[0], 1)
        self.host.close()
        self.host = self.open_host(context=False)
        with self.assertRaisesRegex(ValueError, "trusted completion context"):
            self.host.status("product", NOW)
        self.host.close()
        self.host = self.open_host()
        self.assertTrue(self.host.status("product", NOW)["program_completion_authorized"])

    def test_explicit_authenticated_legacy_mode_does_not_accept_policy_material(self):
        legacy = self.open_host(policy=False, context=False, name="legacy.sqlite")
        self.addCleanup(legacy.close)
        legacy.initialize("product", self.problem["orders"][0]["revision"], ["worker"], NOW)
        self.ready(legacy)
        for material in ({"acceptance_receipts": []}, {"gate_receipts": []}, {"policy_required": True}):
            with self.subTest(material=material), self.assertRaisesRegex(ValueError, "configured action authorizer"):
                legacy.ingest("product", self.completion(host=legacy, gate=False, norm=False, bound=False, **material), NOW)
        result = legacy.ingest("product", self.completion(host=legacy, gate=False, norm=False, bound=False), NOW)
        self.assertTrue(result["program_completion_authorized"])
        self.assertEqual(result["completion_policy_mode"], "authenticated_legacy")
        self.assertEqual(legacy.db.execute("SELECT count(*) FROM completion_controls").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
