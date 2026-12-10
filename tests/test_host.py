"""Durable host scenarios use real SQLite connections and actual subprocesses."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from devgov.continuity import instant, observation_digest
from devgov.core import Registry
from devgov.host import LocalHost, completion_context_sha256, later, utc
from devgov.policy import EvidenceAuthority, PolicyEngine


ROOT = Path(__file__).resolve().parents[1]
NOW = "2026-12-10T00:00:00+00:00"
ROLES = {"reviewer": ["independent_reviewer"], "release": ["release_authority"],
         "planner": ["governance_owner"], "worker": ["worker"]}
SOURCE = "a" * 64
COMPLETION_CONTEXTS = {"product": {"stage": "local", "profile": "standard",
                                    "paths": ["src/app.py"], "record_ids": ["CON-001"]}}


def source_fixture():
    return SOURCE


def authorized_fixture(request, now):
    return {"allowed": True}


def verified_fixture(envelope, expected, now):
    """Trusted test oracle; production tests use the separate crypto authority."""
    if envelope.get("proof") != "fixture-authenticated" or instant(envelope["expires_at"]) <= instant(now):
        raise ValueError("invalid or expired receipt")
    payload = envelope["payload"]
    for key, value in expected.items():
        if key not in {"implementers", "required_role"} and payload.get(key) != value:
            raise ValueError("receipt binding mismatch")
    actor = payload["actor"]
    roles = ROLES.get(actor, [])
    if expected["required_role"] not in roles or actor in expected["implementers"]:
        raise ValueError("unqualified receipt actor")
    return {"actor": actor, "roles": roles, "payload": payload, "envelope_sha256": "fixture"}


class HostTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.registry = Registry(ROOT)
        self.registry.continuity = deepcopy(self.registry.continuity)
        self.registry.continuity["obligations"] = self.registry.continuity["obligations"][:3]
        self.registry.continuity["obligations"][1]["depends_on"] = []
        self.registry.continuity["targets"] = {"product": {
            "required_ids": ["OBL-001", "OBL-002", "OBL-003"], "optional_ids": [], "audit_ids": ["AUD-001"]}}
        self.registry.continuity["audits"] = self.registry.continuity["audits"][:1]
        self.registry.project = deepcopy(self.registry.project)
        self.registry.project["budgets"]["max_reconcile_candidates"] = 1
        self.registry.snapshot = "host-fixture-policy"
        self.db_path = Path(self.temp.name) / "host.sqlite"
        self.host = LocalHost(self.registry, self.db_path, verified_fixture, authorize_action=authorized_fixture, source_observer=source_fixture, completion_contexts=COMPLETION_CONTEXTS)
        self.addCleanup(lambda: self.host.close() if self.host else None)
        self.host.initialize("product", "candidate-1", ["worker"], NOW)

    def envelope(self, kind, subject, observation=None, actor="reviewer", expires=None, **extra):
        payload = {"project_id": self.host.project_id, "target_id": "product", "revision": "candidate-1", "snapshot": self.registry.snapshot, "source_sha256": self.host.current_source(),
                   "kind": kind, "id": subject, "actor": actor, **extra}
        if observation is not None:
            payload["observation"] = observation
        if kind == "completion":
            payload.setdefault("completion_context_sha256", completion_context_sha256(COMPLETION_CONTEXTS["product"]))
        return {"proof": "fixture-authenticated", "expires_at": expires or later(NOW, 3600), "payload": payload}

    def approve(self, subject, expires=None):
        row = next(o for o in self.registry.continuity["obligations"] if o["id"] == subject)
        obs = {"state": "accepted", "receipts": [
            {"id": c["id"], "status": "pass", "evidence_ref": "fixture-evidence"} for c in row["criteria"]]}
        return self.host.ingest("product", self.envelope("obligation", subject, obs, expires=expires), NOW)

    def ready(self):
        for subject in ("OBL-001", "OBL-002", "OBL-003"):
            self.approve(subject)
        return self.host.ingest("product", self.envelope("audit", "AUD-001", {
            "status": "pass", "evidence_ref": "fixture-evidence", "coverage_ref": "all-fixture-capabilities", "unassessed_scope": []}), NOW)

    def complete(self):
        self.ready()
        return self.host.ingest("product", self.envelope("completion", "product", actor="release",
            observation_digest=observation_digest(self.host.observations("product"))), NOW)

    def test_reopen_preserves_pending_work_and_history(self):
        first = self.host.sync("product", NOW)
        ids = [w["work_id"] for w in first["dispatchable"]]
        self.host.close()
        self.host = LocalHost(self.registry, self.db_path, verified_fixture, authorize_action=authorized_fixture, source_observer=source_fixture, completion_contexts=COMPLETION_CONTEXTS)
        second = self.host.sync("product", NOW)
        self.assertEqual(ids, [w["work_id"] for w in second["dispatchable"]])
        self.assertFalse(second["program_completion_authorized"])
        self.assertEqual(self.host.events("product")[0]["kind"], "target_initialized")

    def test_legacy_v1_migration_preserves_records_and_requires_dispatch_authorization(self):
        self.approve("OBL-001")
        claim = self.host.claim("product", "worker", 30, NOW, request_id="legacy-request")
        preserved = {table: [dict(row) for row in self.host.db.execute(f"SELECT * FROM {table}")]
                     for table in ("targets", "receipts", "events")}
        legacy_work = [{key: value for key, value in dict(row).items() if key != "authorization"}
                       for row in self.host.db.execute("SELECT * FROM work ORDER BY work_id")]
        columns = ",".join(legacy_work[0])
        self.host.close()
        self.host = None
        # Rebuild the documented v1 layout without the later authorization
        # column or request ledger. This works on SQLite versions predating
        # DROP COLUMN and exercises a real on-disk upgrade, not a schema mock.
        with sqlite3.connect(self.db_path) as legacy:
            legacy.executescript("""
                CREATE TABLE work_legacy (
                    work_id TEXT PRIMARY KEY, target TEXT NOT NULL REFERENCES targets(id),
                    revision TEXT NOT NULL, snapshot TEXT NOT NULL, kind TEXT NOT NULL,
                    subject TEXT NOT NULL, generation INTEGER NOT NULL, phase TEXT NOT NULL,
                    action TEXT NOT NULL, priority INTEGER NOT NULL, status TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0, fence INTEGER NOT NULL DEFAULT 0,
                    actor TEXT, lease_until TEXT, available_at TEXT NOT NULL,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, request_id TEXT,
                    idempotent INTEGER NOT NULL DEFAULT 0, result TEXT,
                    UNIQUE(target,revision,snapshot,kind,subject,generation,phase)
                );
                DROP TABLE claim_requests;
            """)
            legacy.execute(f"INSERT INTO work_legacy({columns}) SELECT {columns} FROM work")
            legacy.execute("DROP TABLE work")
            legacy.execute("ALTER TABLE work_legacy RENAME TO work")
            legacy.execute("PRAGMA user_version=1")
        for _ in range(2):
            self.host = LocalHost(self.registry, self.db_path, verified_fixture,
                                  authorize_action=authorized_fixture, source_observer=source_fixture, completion_contexts=COMPLETION_CONTEXTS)
            self.assertEqual(self.host.db.execute("PRAGMA user_version").fetchone()[0], 1)
            self.assertIn("authorization", {row[1] for row in self.host.db.execute("PRAGMA table_info(work)")})
            for table, records in preserved.items():
                self.assertEqual([dict(row) for row in self.host.db.execute(f"SELECT * FROM {table}")], records)
            migrated_work = [dict(row) for row in self.host.db.execute("SELECT * FROM work ORDER BY work_id")]
            self.assertEqual([{key: value for key, value in row.items() if key != "authorization"}
                              for row in migrated_work], legacy_work)
            self.assertTrue(all(row["authorization"] is None for row in migrated_work))
            ledger = [dict(row) for row in self.host.db.execute("SELECT * FROM claim_requests")]
            self.assertEqual(len(ledger), 1)
            self.assertEqual((ledger[0]["request_id"], ledger[0]["work_id"], ledger[0]["fence"]),
                             ("legacy-request", claim["work_id"], claim["fence"]))
            self.assertEqual(self.host.db.execute("PRAGMA foreign_key_check").fetchall(), [])
            with self.assertRaisesRegex(ValueError, "missing its dispatch authorization"):
                self.host.finish(claim, {"status": "pass"}, NOW)
            status = self.host.status("product", NOW)
            self.assertEqual(status["structural"]["required_claims_structurally_complete"], 1)
            self.assertFalse(status["program_completion_authorized"])
            self.host.close()
            self.host = None

    def test_future_schema_is_refused_without_changing_schema_or_records(self):
        future_path = Path(self.temp.name) / "future.sqlite"
        with sqlite3.connect(future_path) as future:
            future.execute("CREATE TABLE future_state (id TEXT PRIMARY KEY, value BLOB NOT NULL)")
            future.execute("INSERT INTO future_state VALUES (?,?)", ("preserve", b"future-format\x00receipt"))
            future.execute("PRAGMA user_version=2")
            before = list(future.iterdump())
        with self.assertRaisesRegex(ValueError, "unsupported host database version"):
            LocalHost(self.registry, future_path, verified_fixture,
                      authorize_action=authorized_fixture, source_observer=source_fixture, completion_contexts=COMPLETION_CONTEXTS)
        with sqlite3.connect(future_path) as future:
            self.assertEqual(future.execute("PRAGMA user_version").fetchone()[0], 2)
            self.assertEqual(list(future.iterdump()), before)
            self.assertEqual(future.execute("SELECT value FROM future_state WHERE id='preserve'").fetchone()[0],
                             b"future-format\x00receipt")

    def test_full_frontier_registration_avoids_truncated_queue_starvation(self):
        report = self.host.sync("product", NOW)
        self.assertEqual(len(report["structural"]["candidate_actions"]), 1)
        self.assertEqual({w["subject"] for w in report["dispatchable"]}, {"OBL-001", "OBL-002"})

    def test_atomic_claim_and_idempotent_request(self):
        claim = self.host.claim("product", "worker", 30, NOW, request_id="request-1")
        again = self.host.claim("product", "worker", 30, NOW, request_id="request-1")
        self.assertEqual(claim["work_id"], again["work_id"])
        self.assertEqual(claim["fence"], again["fence"])
        self.assertEqual(again["attempts"], 1)
        with LocalHost(self.registry, self.db_path, verified_fixture, authorize_action=authorized_fixture, source_observer=source_fixture, completion_contexts=COMPLETION_CONTEXTS) as other:
            second = other.claim("product", "worker-2", 30, NOW)
        self.assertNotEqual(claim["work_id"], second["work_id"])

    def test_finished_or_superseded_request_cannot_dispatch_different_work(self):
        claim = self.host.claim("product", "worker", 30, NOW, request_id="request-fixed")
        self.host.finish(claim, {"status": "pass"}, NOW)
        with self.assertRaises(ValueError):
            self.host.claim("product", "worker", 30, NOW, request_id="request-fixed")
        self.assertEqual(self.host.sync("product", NOW)["queue_counts"].get("running", 0), 0)

    def test_concurrent_connections_never_claim_the_same_work(self):
        def claim(actor):
            with LocalHost(self.registry, self.db_path, verified_fixture, authorize_action=authorized_fixture, source_observer=source_fixture, completion_contexts=COMPLETION_CONTEXTS) as host:
                return host.claim("product", actor, 30, NOW)
        with ThreadPoolExecutor(max_workers=4) as pool:
            claims = list(pool.map(claim, ["w1", "w2", "w3", "w4"]))
        ids = [c["work_id"] for c in claims if c]
        self.assertEqual(len(ids), 2)
        self.assertEqual(len(ids), len(set(ids)))

    def test_expired_idempotent_claim_retries_with_fence(self):
        claim = self.host.claim("product", "worker", 5, NOW, idempotent=True)
        self.host.sync("product", later(NOW, 5))
        renewed = self.host.claim("product", "worker", 10, later(NOW, 6), idempotent=True)
        self.assertEqual(claim["work_id"], renewed["work_id"])
        self.assertGreater(renewed["fence"], claim["fence"])
        with self.assertRaisesRegex(ValueError, "fenced"):
            self.host.finish(claim, {"status": "pass"}, later(NOW, 6))

    def test_uncertain_nonidempotent_exit_requires_investigation(self):
        claim = self.host.claim("product", "worker", 5, NOW)
        report = self.host.sync("product", later(NOW, 5))
        same = [w for w in report["dispatchable"] if w["subject"] == claim["subject"]]
        self.assertEqual([w["phase"] for w in same], ["investigate"])
        self.assertIn("blocked", report["queue_counts"])

    def test_heartbeat_extends_live_lease_only(self):
        claim = self.host.claim("product", "worker", 5, NOW)
        self.host.heartbeat(claim, 10, later(NOW, 4))
        report = self.host.sync("product", later(NOW, 6))
        self.assertEqual(report["queue_counts"].get("running"), 1)
        with self.assertRaises(ValueError):
            self.host.heartbeat(claim, 10, later(NOW, 14))

    def test_worker_success_creates_independent_review_not_acceptance(self):
        claim = self.host.claim("product", "worker", 30, NOW)
        result = self.host.finish(claim, {"status": "pass", "exit_code": 0}, NOW)
        self.assertFalse(result["program_completion_authorized"])
        self.assertNotIn(claim["subject"], self.host.observations("product")["items"])
        self.assertTrue(any(w["phase"] == "review" and w["subject"] == claim["subject"] for w in result["dispatchable"]))
        self.assertIsNone(self.host.claim("product", "worker", 30, NOW, phases=["review"]))
        self.assertIsNotNone(self.host.claim("product", "reviewer", 30, NOW, phases=["review"]))

    def test_reviewer_success_without_authenticated_receipt_stays_open(self):
        claim = self.host.claim("product", "worker", 30, NOW)
        self.host.finish(claim, {"status": "pass"}, NOW)
        review = self.host.claim("product", "reviewer", 30, NOW, phases=["review"])
        result = self.host.finish(review, {"status": "pass"}, NOW)
        self.assertIn("awaiting_evidence", result["queue_counts"])
        self.assertEqual(result["structural"]["required_claims_structurally_complete"], 0)

    def test_forged_or_self_review_is_rejected(self):
        env = self.envelope("obligation", "OBL-001", {"state": "accepted", "receipts": []})
        env["proof"] = "forged"
        with self.assertRaises(ValueError):
            self.host.ingest("product", env, NOW)
        env["proof"] = "fixture-authenticated"
        env["payload"]["actor"] = "worker"
        with self.assertRaises(ValueError):
            self.host.ingest("product", env, NOW)

    def test_all_acceptance_still_needs_completion_authority(self):
        ready = self.ready()
        self.assertEqual(ready["structural"]["status"], "structurally_ready_for_trusted_review")
        self.assertFalse(ready["program_completion_authorized"])
        self.assertTrue(any(w["phase"] == "completion" for w in ready["dispatchable"]))
        self.assertTrue(self.complete()["program_completion_authorized"])

    def test_premature_completion_and_changed_observation_binding_rejected(self):
        with self.assertRaisesRegex(ValueError, "unmet"):
            self.host.ingest("product", self.envelope("completion", "product", actor="release", observation_digest="fake"), NOW)
        self.ready()
        with self.assertRaisesRegex(ValueError, "binding"):
            self.host.ingest("product", self.envelope("completion", "product", actor="release", observation_digest="fake"), NOW)

    def test_expired_receipt_reopens_work_and_revokes_completion(self):
        self.complete()
        self.approve("OBL-001", expires=later(NOW, 10))
        result = self.host.sync("product", later(NOW, 10))
        self.assertFalse(result["program_completion_authorized"])
        self.assertTrue(any(w["subject"] == "OBL-001" for w in result["dispatchable"]))

    def test_new_discovery_reopens_completed_target(self):
        self.complete()
        result = self.host.add_finding("product", {"id": "F-new", "severity": "blocking",
            "description": "Real recovery is missing", "owner": "orchestrator"}, "auditor", NOW)
        self.assertFalse(result["program_completion_authorized"])
        self.assertTrue(any(w["kind"] == "finding" for w in result["dispatchable"]))

    def test_revision_rebase_invalidates_old_evidence_and_claims(self):
        self.approve("OBL-001")
        claim = self.host.claim("product", "worker", 30, NOW)
        result = self.host.rebase("product", "candidate-2", NOW)
        self.assertEqual(result["revision"], "candidate-2")
        self.assertEqual(self.host.observations("product")["items"], {})
        with self.assertRaises(ValueError):
            self.host.finish(claim, {"status": "pass"}, NOW)
        with self.assertRaises(ValueError):
            self.approve("OBL-001")

    def test_incidents_do_not_cross_targets_or_revisions(self):
        self.registry.continuity["targets"]["other"] = deepcopy(self.registry.continuity["targets"]["product"])
        self.host.completion_contexts["other"] = COMPLETION_CONTEXTS["product"]
        self.host.initialize("other", "candidate-1", ["worker"], NOW)
        for target in ("product", "other", "product"):
            claim = self.host.claim(target, "worker", 30, NOW, idempotent=True)
            self.host.finish(claim, {"status": "failed", "reason": "connection_reset"}, NOW,
                             trusted_signal="execution_transient")
            self.assertFalse(self.host.observations(target)["findings"])
            if target == "other":
                self.host.rebase("product", "candidate-2", NOW)
        self.assertEqual(self.host.db.execute("SELECT COUNT(*) FROM incidents").fetchone()[0], 3)

    def test_retry_exhaustion_investigates_and_leaves_independent_work_available(self):
        claim = self.host.claim("product", "worker", 30, NOW, idempotent=True)
        result = self.host.finish(claim, {"status": "failed", "exit_code": 1, "reason": "connection_reset"}, NOW,
                                  trusted_signal="execution_transient")
        self.assertIn("retry", result["queue_counts"])
        again = self.host.claim("product", "worker", 30, later(NOW, 2), phases=["implement"], idempotent=True)
        self.assertEqual(again["work_id"], claim["work_id"])
        result = self.host.finish(again, {"status": "failed", "exit_code": 1, "reason": "connection_reset"}, later(NOW, 2),
                                  trusted_signal="execution_transient")
        phases = {(w["subject"], w["phase"]) for w in result["dispatchable"]}
        self.assertIn((claim["subject"], "investigate"), phases)
        self.assertIn(("OBL-002", "implement"), phases)
        detail = json.loads(self.host.db.execute("SELECT detail FROM incidents").fetchone()[0])
        self.assertEqual(len(self.host.observations("product")["findings"]), 1)
        self.assertEqual(detail["route"]["action"], "replan_or_investigate")
        self.assertFalse(detail["route"]["auto_eligible"])

    def test_unknown_failure_is_investigated_without_retrying_idempotent_work(self):
        claim = self.host.claim("product", "worker", 30, NOW, idempotent=True)
        report = self.host.finish(claim, {"status": "failed", "exit_code": 1, "reason": "nonzero_exit",
                                        "signal": "execution_transient", "trusted_signal": "execution_transient"}, NOW)
        work = self.host.db.execute("SELECT status,attempts FROM work WHERE work_id=?", (claim["work_id"],)).fetchone()
        self.assertEqual((work["status"], work["attempts"]), ("blocked", 1))
        self.assertIsNone(self.host.claim("product", "worker", 30, later(NOW, 2),
                                        phases=["implement"], idempotent=True, work_id=claim["work_id"]))
        phases = {(w["subject"], w["phase"]) for w in report["dispatchable"]}
        self.assertIn((claim["subject"], "investigate"), phases)
        self.assertIn(("OBL-002", "implement"), phases)
        detail = json.loads(self.host.db.execute("SELECT detail FROM incidents").fetchone()[0])
        self.assertEqual(detail["signal"], "unknown")
        self.assertEqual(detail["route"]["action"], "investigate_without_mutation")

    def test_timeout_alone_does_not_establish_a_transient_execution_cause(self):
        claim = self.host.claim("product", "worker", 30, NOW, idempotent=True)
        self.host.finish(claim, {"status": "timeout", "reason": "deadline_exceeded"}, NOW)
        detail = json.loads(self.host.db.execute("SELECT detail FROM incidents").fetchone()[0])
        self.assertEqual(detail["signal"], "unknown")
        self.assertIsNone(detail["route"]["cause_hypothesis"])
        self.assertEqual(self.host.db.execute("SELECT status FROM work WHERE work_id=?", (claim["work_id"],)).fetchone()[0], "blocked")

    def test_nonautomatic_causal_route_and_registry_retry_ceiling_are_enforced(self):
        self.host.max_attempts = 5
        claim = self.host.claim("product", "worker", 30, NOW, idempotent=True)
        self.host.finish(claim, {"status": "failed", "reason": "invalid_oracle"}, NOW, trusted_signal="oracle_defect")
        self.assertEqual(self.host.db.execute("SELECT status FROM work WHERE work_id=?", (claim["work_id"],)).fetchone()[0], "blocked")
        other = self.host.claim("product", "worker", 30, NOW, phases=["implement"], idempotent=True)
        self.host.finish(other, {"status": "failed", "reason": "connection_reset"}, NOW, trusted_signal="execution_transient")
        again = self.host.claim("product", "worker", 30, later(NOW, 2), phases=["implement"], idempotent=True,
                                work_id=other["work_id"])
        self.assertEqual(again["attempts"], self.registry.project["budgets"]["max_same_fingerprint_attempts"])
        self.host.finish(again, {"status": "failed", "reason": "connection_reset"}, later(NOW, 2), trusted_signal="execution_transient")
        self.assertEqual(self.host.db.execute("SELECT status FROM work WHERE work_id=?", (other["work_id"],)).fetchone()[0], "blocked")

    def test_trusted_retry_signal_does_not_make_nonidempotent_work_replayable(self):
        claim = self.host.claim("product", "worker", 30, NOW)
        report = self.host.finish(claim, {"status": "failed", "reason": "connection_reset"}, NOW,
                                  trusted_signal="execution_transient")
        self.assertNotIn("retry", report["queue_counts"])
        self.assertTrue(any(w["phase"] == "investigate" and w["subject"] == claim["subject"]
                            for w in report["dispatchable"]))

    def test_watchdog_reads_stale_scan_without_refreshing_it(self):
        self.assertEqual(self.host.health("product", NOW)["status"], "healthy")
        health = self.host.health("product", later(NOW, 121))
        self.assertEqual(health["status"], "stale")
        self.assertEqual(health["last_successful_scan"], NOW)

    def test_real_command_success_persists_logs_and_review_work(self):
        result = self.host.run_once("product", {"implement": {
            "argv": ["{python}", "-c", "import json,sys; print(json.load(open(sys.argv[1]))['claim']['subject'])", "{task_file}"],
            "actor": "worker", "timeout_s": 2}}, now=NOW)
        self.assertTrue(result["executed"])
        self.assertEqual(result["result"]["status"], "pass")
        self.assertTrue((Path(result["result"]["output_dir"]) / "stdout.log").exists())
        self.assertTrue(any(w["phase"] == "review" for w in result["target"]["dispatchable"]))
        self.assertFalse(result["target"]["program_completion_authorized"])

    def test_run_budget_is_persisted_as_pause_not_completion(self):
        self.host.rebase("product", "candidate-2", utc())
        result = self.host.run("product", {"implement": {"argv": ["{python}", "-c", "pass"], "actor": "worker", "timeout_s": 2}}, max_steps=1)
        self.assertEqual(result["status"], "paused_budget")
        self.assertFalse(result["target"]["program_completion_authorized"])
        self.assertEqual(result["target"]["last_run_state"], "paused_budget")

    def test_unsigned_database_acceptance_cannot_substitute_for_receipts(self):
        state = self.host.observations("product")
        state["items"]["OBL-001"] = {"state": "accepted", "receipts": [{"id": "OBL-001-AC1", "status": "pass", "reviewer": "reviewer", "evidence_ref": "forged"}]}
        self.host.db.execute("UPDATE targets SET state=? WHERE id='product'", (json.dumps(state),))
        self.host.sync("product", NOW)
        self.assertEqual(self.host.observations("product")["items"]["OBL-001"]["state"], "open")

    def test_read_only_status_does_not_refresh_watchdog_or_events(self):
        before = len(self.host.events("product"))
        status = self.host.status("product", later(NOW, 121))
        self.assertTrue(status["read_only"])
        self.assertEqual(status["last_scan"], NOW)
        self.assertEqual(len(self.host.events("product")), before)
        self.assertEqual(self.host.health("product", later(NOW, 121))["status"], "stale")

    def test_dispatch_without_authorizer_or_with_denial_does_not_run(self):
        self.host.authorize_action = None
        with self.assertRaisesRegex(ValueError, "authorizer"):
            self.host.claim("product", "worker", now=NOW)
        self.host.authorize_action = lambda request, now: {"allowed": False, "reasons": ["scope denied"]}
        self.assertIsNone(self.host.claim("product", "worker", now=NOW))
        self.assertEqual(self.host.sync("product", NOW)["queue_counts"], {"queued": 2})

    def test_signed_replan_creates_new_generation_after_investigation(self):
        claim = self.host.claim("product", "worker", 30, NOW)
        self.host.finish(claim, {"status": "failed", "exit_code": 1}, NOW)
        env = self.envelope("replan", claim["work_id"], {"reason": "Corrected execution setup"}, actor="planner")
        result = self.host.ingest("product", env, NOW)
        candidate = next(w for w in result["dispatchable"] if w["subject"] == claim["subject"])
        self.assertEqual(candidate["phase"], "implement")
        self.assertEqual(candidate["generation"], claim["generation"] + 1)
        self.assertEqual(candidate["attempts"], 0)

    def real_authority(self):
        authority = EvidenceAuthority.create(Path(self.temp.name) / "trust", "host-real-crypto", {
            actor: {"roles": roles} for actor, roles in ROLES.items()})
        policy = {"schema_version": 1, "project_id": "host-real-crypto", "snapshot": self.registry.snapshot,
                  "grants": [{"actor": actor, "actions": actions, "targets": ["product"], "paths": ["*"], "record_ids": ["*"]}
                             for actor, actions in [("worker", ["execute"]), ("reviewer", ["review"]), ("release", ["release"])]],
                  "profiles": {"standard": {"allow_deferred": []}}, "nonwaivable": [],
                  "protected_paths": [], "required_gates": {"local": []}, "debt_budget": {"max_open": 0, "max_risk": 0}}
        engine = PolicyEngine(policy, authority)
        self.host.verify_receipt = authority.verify_receipt
        self.host.authorize_action = engine.evaluate
        self.host.project_id = "host-real-crypto"
        return authority

    def deferral_policy(self, max_open=2, max_risk=3, grant_expires=None):
        authority = self.real_authority()
        policy = deepcopy(self.host.authorize_action.__self__.policy)
        policy["profiles"]["standard"]["allow_deferred"] = ["technical_debt"]
        policy["debt_budget"] = {"max_open": max_open, "max_risk": max_risk}
        grant = {"actor": "planner", "actions": ["waive"], "targets": ["product"],
                 "paths": ["*"], "record_ids": ["*"]}
        if grant_expires:
            grant["expires_at"] = grant_expires
        policy["grants"].append(grant)
        engine = PolicyEngine(policy, authority)
        self.host.authorize_action = engine.evaluate_host_action
        self.host.authorize_deferral = engine.evaluate
        return authority, engine

    def signed(self, authority, kind, subject, observation=None, actor="reviewer", **extra):
        return authority.sign(actor, self.envelope(kind, subject, observation, actor=actor, **extra)["payload"], NOW)

    def finding(self, identifier="F-debt", severity="nonblocking"):
        return self.host.add_finding("product", {"id": identifier, "severity": severity,
            "description": "Bounded cleanup", "owner": "worker",
            "paths": ["src/app.py"], "record_ids": ["CON-001"]}, "reviewer", NOW)

    def deferral(self, authority, subject="F-debt", kind="finding", risk=1, expires=None, **waiver_changes):
        if kind == "finding":
            scope = next(f for f in self.host.observations("product")["findings"] if f["id"] == subject)
        else:
            scope = next(o for o in self.registry.continuity["obligations"] if o["id"] == subject)
        expires = expires or later(NOW, 600)
        payload = self.envelope("waiver", "W-" + subject, actor="planner")["payload"]
        payload.update(subject_kind=kind, subject_id=subject, scope=scope.get("paths", []),
                       record_ids=scope.get("record_ids", []), profile="standard", target_stage="local",
                       category="technical_debt", risk=risk, reason="Bounded cleanup after current delivery",
                       owner="worker", expires_at=expires, exit_condition="Cleanup independently reviewed",
                       evidence_ref="fixture:debt-assessment")
        payload.update(waiver_changes)
        waiver = authority.sign("planner", payload, NOW)
        observation = {"disposition" if kind == "finding" else "state": "deferred",
                       "evidence_ref": "fixture:independent-review", "waiver_ref": payload["id"],
                       "waiver": waiver, "next_review_at": expires}
        return self.signed(authority, kind, subject, observation)

    def ready_signed(self, authority):
        for row in self.registry.continuity["obligations"]:
            self.host.ingest("product", self.signed(authority, "obligation", row["id"], {
                "state": "accepted", "receipts": [{"id": c["id"], "status": "pass", "evidence_ref": "fixture:checks"}
                                                    for c in row["criteria"]]}), NOW)
        return self.host.ingest("product", self.signed(authority, "audit", "AUD-001", {
            "status": "pass", "evidence_ref": "fixture:audit", "coverage_ref": "all-fixture-capabilities", "unassessed_scope": []}), NOW)

    def test_signed_reviewer_cannot_defer_without_governance_evidence_or_permission(self):
        authority, engine = self.deferral_policy()
        self.finding()
        forged = self.signed(authority, "finding", "F-debt", {"disposition": "deferred",
            "evidence_ref": "observation only", "waiver_ref": "nonexistent-unsigned-waiver",
            "next_review_at": later(NOW, 600)})
        with self.assertRaisesRegex(ValueError, "embedded signed governance waiver"):
            self.host.ingest("product", forged, NOW)
        engine.policy["profiles"]["standard"]["allow_deferred"] = []
        engine.policy["debt_budget"] = {"max_open": 0, "max_risk": 0}
        with self.assertRaisesRegex(ValueError, "risk profile forbids"):
            self.host.ingest("product", self.deferral(authority), NOW)
        self.assertEqual(self.host.db.execute("SELECT COUNT(*) FROM receipts WHERE kind='finding'").fetchone()[0], 0)
        self.assertEqual(self.host.observations("product")["findings"][0]["disposition"], "open")

    def test_valid_deferral_survives_restart_and_expiry_reopens_completed_target(self):
        authority, engine = self.deferral_policy(max_open=1, max_risk=1)
        self.ready_signed(authority)
        self.finding()
        expires = later(NOW, 30)
        report = self.host.ingest("product", self.deferral(authority, expires=expires), NOW)
        self.assertEqual(report["active_debt"]["count"], 1)
        self.assertEqual(report["next_wakeup_at"], expires)
        completed = self.host.ingest("product", self.signed(authority, "completion", "product", actor="release",
            observation_digest=observation_digest(self.host.observations("product"))), NOW)
        self.assertTrue(completed["program_completion_authorized"])
        self.host.close()
        self.host = LocalHost(self.registry, self.db_path, authority.verify_receipt,
                              authorize_action=engine.evaluate_host_action, authorize_deferral=engine.evaluate,
                              project_id="host-real-crypto", source_observer=source_fixture, completion_contexts=COMPLETION_CONTEXTS)
        reopened = self.host.status("product", NOW)
        self.assertTrue(reopened["program_completion_authorized"])
        self.assertEqual(reopened["active_debt"]["risk"], 1)
        expired = self.host.sync("product", expires)
        self.assertFalse(expired["program_completion_authorized"])
        self.assertEqual(expired["active_debt"]["count"], 0)
        self.assertEqual(self.host.observations("product")["findings"][0]["disposition"], "open")
        self.assertTrue(any(w["subject"] == "F-debt" for w in expired["dispatchable"]))

    def test_complete_persisted_debt_limits_count_and_risk_after_restart(self):
        authority, engine = self.deferral_policy(max_open=1, max_risk=2)
        self.finding("F-first")
        self.host.ingest("product", self.deferral(authority, "F-first", risk=2), NOW)
        self.host.close()
        self.host = LocalHost(self.registry, self.db_path, authority.verify_receipt,
                              authorize_action=engine.evaluate_host_action, authorize_deferral=engine.evaluate,
                              project_id="host-real-crypto", source_observer=source_fixture, completion_contexts=COMPLETION_CONTEXTS)
        self.finding("F-second")
        candidate = self.deferral(authority, "F-second", risk=1)
        candidate["payload"]["observation"]["active_debt"] = []
        candidate = authority.sign("reviewer", candidate["payload"], NOW)
        before = list(self.host.db.iterdump())
        with self.assertRaisesRegex(ValueError, "cumulative debt budget"):
            self.host.ingest("product", candidate, NOW)
        self.assertEqual(list(self.host.db.iterdump()), before)
        engine.policy["debt_budget"]["max_open"] = 2
        with self.assertRaisesRegex(ValueError, "cumulative debt budget"):
            self.host.ingest("product", candidate, NOW)
        self.assertEqual(list(self.host.db.iterdump()), before)
        engine.policy["debt_budget"]["max_risk"] = 3
        accepted = self.host.ingest("product", candidate, NOW)
        self.assertEqual((accepted["active_debt"]["count"], accepted["active_debt"]["risk"]), (2, 3))

    def test_required_work_and_blocking_findings_cannot_be_deferred_or_downgraded(self):
        authority, _ = self.deferral_policy()
        with self.assertRaisesRegex(ValueError, "required obligations"):
            self.host.ingest("product", self.deferral(authority, "OBL-001", kind="obligation"), NOW)
        for severity in ("blocking", "unknown"):
            subject = "F-" + severity
            self.finding(subject, severity)
            candidate = self.deferral(authority, subject)
            with self.assertRaisesRegex(ValueError, "blocking or unknown"):
                self.host.ingest("product", candidate, NOW)
            candidate["payload"]["observation"]["severity"] = "nonblocking"
            candidate = authority.sign("reviewer", candidate["payload"], NOW)
            with self.assertRaisesRegex(ValueError, "identity, severity or scope"):
                self.host.ingest("product", candidate, NOW)

    def test_optional_obligation_can_be_deferred_without_counting_as_acceptance(self):
        target = self.registry.continuity["targets"]["product"]
        target["required_ids"].remove("OBL-002")
        target["optional_ids"].append("OBL-002")
        authority, _ = self.deferral_policy()
        result = self.host.ingest("product", self.deferral(authority, "OBL-002", kind="obligation"), NOW)
        self.assertEqual(result["active_debt"]["count"], 1)
        self.assertEqual(result["active_debt"]["items"][0]["id"], "OBL-002")
        self.assertEqual(result["structural"]["required_claims_structurally_complete"], 0)
        self.assertFalse(result["program_completion_authorized"])
        self.assertEqual(self.host.observations("product")["items"]["OBL-002"]["state"], "deferred")

    def test_waiver_subject_source_and_registered_scope_are_bound(self):
        authority, _ = self.deferral_policy()
        self.finding()
        for changes in ({"subject_id": "F-other"}, {"source_sha256": "b" * 64},
                        {"scope": []}, {"record_ids": []}):
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):
                    self.host.ingest("product", self.deferral(authority, **changes), NOW)
        self.assertEqual(self.host.sync("product", NOW)["active_debt"]["count"], 0)

    def test_waiver_grant_expiry_and_revocation_are_rechecked_before_dispatch(self):
        authority, engine = self.deferral_policy(grant_expires=later(NOW, 15))
        self.finding()
        accepted = self.host.ingest("product", self.deferral(authority), NOW)
        self.assertEqual(accepted["next_wakeup_at"], later(NOW, 15))
        claim = self.host.claim("product", "worker", now=later(NOW, 15), kinds=["finding"])
        self.assertEqual(claim["subject"], "F-debt")
        self.assertEqual(self.host.observations("product")["findings"][0]["disposition"], "open")
        engine.policy["grants"][-1].pop("expires_at")
        self.host.ingest("product", self.deferral(authority), NOW)
        config_path = authority.root / "trust.json"
        config = json.loads(config_path.read_text())
        config["principals"]["planner"]["active"] = False
        config_path.write_text(json.dumps(config))
        revoked = self.host.sync("product", NOW)
        self.assertEqual(revoked["active_debt"]["count"], 0)
        self.assertEqual(self.host.observations("product")["findings"][0]["disposition"], "open")

    def test_missing_trusted_callbacks_fail_without_erasing_persisted_evidence(self):
        authority, engine = self.deferral_policy()
        self.finding()
        self.host.ingest("product", self.deferral(authority), NOW)
        before = list(self.host.db.iterdump())
        self.host.verify_receipt = None
        with self.assertRaisesRegex(ValueError, "configured receipt verifier"):
            self.host.sync("product", NOW)
        self.assertEqual(list(self.host.db.iterdump()), before)
        self.host.verify_receipt = authority.verify_receipt
        self.host.authorize_deferral = None
        for operation in (self.host.sync, self.host.status):
            with self.assertRaisesRegex(ValueError, "configured deferral authorizer"):
                operation("product", NOW)
            self.assertEqual(list(self.host.db.iterdump()), before)
        self.host.authorize_deferral = engine.evaluate
        self.assertEqual(self.host.status("product", NOW)["active_debt"]["count"], 1)

    def test_real_signed_review_from_subprocess_advances_only_reviewed_obligation(self):
        authority = self.real_authority()
        worker = self.host.run_once("product", {"implement": {"argv": ["{python}", "-c", "print('implemented')"], "actor": "worker"}}, now=NOW)
        subject = self.host.db.execute("SELECT subject FROM work WHERE work_id=?", (worker["work_id"],)).fetchone()[0]
        row = next(o for o in self.registry.continuity["obligations"] if o["id"] == subject)
        obs = {"state": "accepted", "receipts": [{"id": c["id"], "status": "pass", "evidence_ref": "real-process-fixture"} for c in row["criteria"]]}
        envelope = authority.sign("reviewer", self.envelope("obligation", subject, obs)["payload"], NOW)
        review = self.host.run_once("product", {"review": {"argv": ["{python}", "-c", "import sys; print(sys.argv[1])", json.dumps({"receipt": envelope})], "actor": "reviewer"}}, now=later(NOW, 1))
        self.assertTrue(review["executed"])
        self.assertEqual(review["result"]["status"], "pass")
        self.assertEqual(self.host.observations("product")["items"][subject]["state"], "accepted")
        self.assertFalse(review["target"]["program_completion_authorized"])
        config_path = authority.root / "trust.json"
        config = json.loads(config_path.read_text())
        config["principals"]["reviewer"]["active"] = False
        config_path.write_text(json.dumps(config))
        self.assertEqual(self.host.status("product", NOW)["structural"]["required_claims_structurally_complete"], 0)

    def test_receipt_not_cached_database_fields_is_authoritative(self):
        self.host.ingest("product", self.envelope("obligation", "OBL-001", {"state": "open"}), NOW)
        state = self.host.observations("product")
        state["items"]["OBL-001"] = {"state": "accepted", "receipts": [{"id": "OBL-001-AC1", "status": "pass", "reviewer": "reviewer", "evidence_ref": "forged"}]}
        self.host.db.execute("UPDATE targets SET state=? WHERE id='product'", (json.dumps(state),))
        self.assertEqual(self.host.status("product", NOW)["structural"]["required_claims_structurally_complete"], 0)

    def test_expired_dependency_suspends_already_queued_dependent_work(self):
        self.approve("OBL-001", expires=later(NOW, 10))
        before = self.host.sync("product", NOW)
        self.assertIn("OBL-003", [w["subject"] for w in before["dispatchable"]])
        after = self.host.sync("product", later(NOW, 10))
        self.assertNotIn("OBL-003", [w["subject"] for w in after["dispatchable"]])
        self.assertTrue(any(w["subject"] == "OBL-003" and w["status"] == "waiting_dependencies" for w in after["blocked_work"]))
        claim = self.host.claim("product", "worker", now=later(NOW, 10), phases=["implement"])
        self.assertNotEqual(claim["subject"], "OBL-003")

    def test_dependency_expiry_invalidates_running_claim_before_finish(self):
        self.approve("OBL-001", expires=later(NOW, 10))
        claim = self.host.claim("product", "worker", 30, NOW)
        self.assertEqual(claim["subject"], "OBL-003")
        with self.assertRaisesRegex(ValueError, "dependencies"):
            self.host.finish(claim, {"status": "pass"}, later(NOW, 10))
        report = self.host.sync("product", later(NOW, 10))
        self.assertTrue(any(w["subject"] == "OBL-003" and w["phase"] == "investigate" for w in report["dispatchable"]))

    def test_missing_review_evidence_has_wakeup_and_investigation(self):
        for _ in range(2):
            claim = self.host.claim("product", "worker", 30, NOW, phases=["implement"])
            self.host.finish(claim, {"status": "pass"}, NOW)
            review = self.host.claim("product", "reviewer", 30, NOW, phases=["review"])
            self.host.finish(review, {"status": "pass"}, NOW)
        waiting = self.host.sync("product", NOW)
        self.assertEqual(waiting["status"], "waiting")
        self.assertEqual(waiting["next_wakeup_at"], later(NOW, 60))
        later_report = self.host.sync("product", later(NOW, 1000))
        self.assertEqual(later_report["status"], "active")
        self.assertTrue(all(w["phase"] == "investigate" for w in later_report["dispatchable"]))
        self.assertFalse(later_report["program_completion_authorized"])

    def test_actor_capacity_is_atomic_and_defaults_to_one(self):
        claim = self.host.claim("product", "worker", 30, NOW)
        self.assertIsNotNone(claim)
        with LocalHost(self.registry, self.db_path, verified_fixture, authorize_action=authorized_fixture, source_observer=source_fixture, completion_contexts=COMPLETION_CONTEXTS) as other:
            self.assertIsNone(other.claim("product", "worker", 30, NOW))
            second = other.claim("product", "worker-2", 30, NOW)
        self.assertIsNotNone(second)

    def test_model_phase_cannot_bypass_qualification_with_an_argv(self):
        profile = {"execution_kind": "model", "argv": ["{python}", "-c", "pass"], "actor": "worker"}
        with self.assertRaisesRegex(ValueError, "qualified profile resolver"):
            self.host.run_once("product", {"implement": profile}, now=NOW)
        self.assertEqual(self.host.sync("product", NOW)["queue_counts"], {"queued": 2})

    def test_unqualified_model_waits_then_reconsiders_without_duplicate_work(self):
        self.host.profile_resolver = lambda work, state, now: None
        config = {"implement": {"execution_kind": "model", "model_request": {"task_class": "T1"}}}
        result = self.host.run_once("product", config, now=NOW)
        self.assertFalse(result["executed"])
        self.assertEqual(result["target"]["queue_counts"], {"blocked_profile": 2})
        self.assertEqual(result["target"]["next_wakeup_at"], later(NOW, 60))
        self.host.run_once("product", config, now=later(NOW, 1))
        self.assertEqual(self.host.db.execute("SELECT COUNT(*) FROM work").fetchone()[0], 2)
        self.assertEqual(len(self.host.sync("product", later(NOW, 60))["dispatchable"]), 2)

    def test_resolved_model_binding_is_recorded_and_pinned_to_selected_work(self):
        selected = []
        def resolver(work, state, now):
            selected.append(work["work_id"])
            return {"actor": "worker", "argv": ["{python}", "-c", "print('qualified execution')"],
                    "timeout_s": 2, "model_binding": {"profile_digest": "a" * 64, "evaluation_id": "E-1"}}
        self.host.profile_resolver = resolver
        result = self.host.run_once("product", {"implement": {"execution_kind": "model"}}, now=NOW)
        self.assertEqual(result["work_id"], selected[0])
        self.assertEqual(result["result"]["model_binding"]["evaluation_id"], "E-1")
        task = json.loads((Path(result["result"]["output_dir"]) / "task.json").read_text())
        self.assertEqual(task["authorization"]["model_binding"]["profile_digest"], "a" * 64)

    def test_dirty_source_change_reopens_signed_acceptance_without_new_head(self):
        self.complete()
        self.host.source_observer = lambda: "b" * 64
        result = self.host.status("product", NOW)
        self.assertEqual(result["source_sha256"], "b" * 64)
        self.assertFalse(result["program_completion_authorized"])
        self.assertEqual(result["structural"]["required_claims_structurally_complete"], 0)

    def test_implementation_may_edit_source_but_exit_cannot_accept_it(self):
        self.approve("OBL-001")
        claim = self.host.claim("product", "worker", 30, NOW)
        self.assertEqual(claim["subject"], "OBL-003")
        self.host.source_observer = lambda: "b" * 64
        result = self.host.finish(claim, {"status": "pass"}, NOW)
        self.assertFalse(result["program_completion_authorized"])
        self.assertEqual(result["structural"]["required_claims_structurally_complete"], 0)
        self.assertTrue(any(w["subject"] == "OBL-003" and w["phase"] == "review" for w in result["blocked_work"]))

    def test_source_mutation_during_scan_cannot_mix_acceptance_bindings(self):
        values = iter(["a" * 64, "b" * 64])
        self.host.source_observer = lambda: next(values)
        with self.assertRaisesRegex(ValueError, "source changed during reconciliation"):
            self.host.sync("product", NOW)

    def test_default_observer_uses_real_worktree_bytes(self):
        candidate = Path(self.temp.name) / "candidate"
        candidate.mkdir()
        source = candidate / "feature.txt"
        source.write_text("working feature")
        def git(*args):
            return subprocess.check_output(["git", "-C", str(candidate), *args], stderr=subprocess.PIPE)
        git("init", "-q")
        git("add", ".")
        git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "candidate")
        self.registry.root = candidate
        self.host.close()
        self.host = LocalHost(self.registry, Path(self.temp.name) / "real-host.sqlite", verified_fixture,
                              authorize_action=authorized_fixture, completion_contexts=COMPLETION_CONTEXTS)
        self.host.initialize("product", "candidate-1", ["worker"], NOW)
        before = self.complete()
        self.assertTrue(before["program_completion_authorized"])
        head = git("rev-parse", "HEAD")
        source.write_text("broken after acceptance")
        after = self.host.status("product", NOW)
        self.assertEqual(head, git("rev-parse", "HEAD"))
        self.assertNotEqual(before["source_sha256"], after["source_sha256"])
        self.assertFalse(after["program_completion_authorized"])

    def test_live_reviewer_signature_uses_actual_finish_clock_after_setup(self):
        authority = self.real_authority()
        self.host.rebase("product", "live-candidate", utc())
        worker = self.host.run_once("product", {"implement": {
            "actor": "worker", "argv": ["{python}", "-c", "pass"], "timeout_s": 2}})
        subject = self.host.db.execute("SELECT subject FROM work WHERE work_id=?", (worker["work_id"],)).fetchone()[0]
        row = next(o for o in self.registry.continuity["obligations"] if o["id"] == subject)
        payload = self.envelope("obligation", subject, {"state": "accepted", "receipts": [
            {"id": c["id"], "status": "pass", "evidence_ref": "live-clock-fixture"} for c in row["criteria"]]})["payload"]
        payload["revision"] = "live-candidate"
        script = "from devgov.policy import EvidenceAuthority; import json,sys; print(json.dumps({'receipt': EvidenceAuthority(sys.argv[1]).sign('reviewer', json.loads(sys.argv[2]))}))"
        original_sync = self.host.sync
        def delayed_scan(*args, **kwargs):
            time.sleep(.08)
            return original_sync(*args, **kwargs)
        with patch.object(self.host, "sync", side_effect=delayed_scan):
            reviewed = self.host.run_once("product", {"review": {"actor": "reviewer", "timeout_s": 2,
                "argv": ["{python}", "-c", script, str(authority.root), json.dumps(payload)]}})
        self.assertTrue(reviewed["executed"])
        self.assertEqual(reviewed["result"]["status"], "pass", reviewed)
        self.assertEqual(self.host.observations("product")["items"][subject]["state"], "accepted")


if __name__ == "__main__":
    unittest.main()
