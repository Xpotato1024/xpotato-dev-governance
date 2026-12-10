"""Optional local, durable XDG host. Pure evaluators do not depend on this module.

The SQLite file and receipt verifier belong to the trusted host. Running an argv
is not a sandbox. External effects require an idempotent profile or their own
fencing; uncertain non-idempotent executions are investigated, never replayed.
"""
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import uuid

from .continuity import instant, observation_digest, reconcile
from .core import canonical, digest, require


def utc(value=None):
    return instant(value).isoformat() if value is not None else datetime.now(timezone.utc).isoformat()


def later(now, seconds):
    return (instant(now) + timedelta(seconds=seconds)).isoformat()


def positive(value, name):
    require(isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value) and value > 0, f"invalid {name}")


def _completion_context(context):
    """Normalize host-owned completion scope; a receipt cannot select it."""
    from .policy import _path
    require(isinstance(context, dict) and set(context) == {"stage", "profile", "paths", "record_ids"},
            "completion context requires stage, profile, paths and record_ids")
    for key in ("stage", "profile"):
        require(isinstance(context[key], str) and context[key].strip(), "invalid completion " + key)
    for key in ("paths", "record_ids"):
        values = context[key]
        require(isinstance(values, list) and values and
                all(isinstance(value, str) and value.strip() for value in values) and
                len(values) == len(set(values)), "complete nonempty completion " + key + " required")
    return {"stage": context["stage"], "profile": context["profile"],
            "paths": sorted(_path(path) for path in context["paths"]), "record_ids": sorted(context["record_ids"])}


def completion_context_sha256(context):
    """Bind a completion signer's decision to the host-selected release scope."""
    return digest(_completion_context(context))


class LocalHost:
    """One-machine SQLite controller; API calls are trusted host operations.

    verify_receipt(envelope, expected_binding, now) returns authenticated
    {actor, roles, payload, envelope_sha256}, or raises ValueError. No verifier
    means observations can be collected but no accepted claim can be ingested.
    """
    def __init__(self, registry, db_path, verify_receipt=None, *, max_attempts=2,
                 retry_delay_s=1, review_interval_s=60, authorize_action=None,
                 project_id="xdg", profile_resolver=None, source_observer=None,
                 authorize_deferral=None, completion_contexts=None):
        require(type(max_attempts) is int and max_attempts > 0, "invalid retry limit")
        positive(retry_delay_s, "retry delay")
        positive(review_interval_s, "review interval")
        self.registry, self.verify_receipt = registry, verify_receipt
        self.authorize_action, self.project_id = authorize_action, project_id
        self.authorize_deferral = authorize_deferral
        require(completion_contexts is None or isinstance(completion_contexts, dict),
                "completion_contexts must be a host-controlled target map")
        self.completion_contexts = deepcopy(completion_contexts or {})
        for target, context in self.completion_contexts.items():
            require(target in registry.continuity["targets"], "unknown completion context target")
            _completion_context(context)
        self._completion_deadlines = {}
        self.profile_resolver = profile_resolver
        self.source_observer = source_observer
        require(isinstance(project_id, str) and project_id, "host project ID required")
        self.max_attempts, self.retry_delay_s = max_attempts, retry_delay_s
        self.review_interval_s = review_interval_s
        self.db_path = Path(db_path).expanduser().resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(self.db_path), timeout=10, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        require(version in (0, 1), "unsupported host database version")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS targets (
                id TEXT PRIMARY KEY, revision TEXT NOT NULL, snapshot TEXT NOT NULL,
                state TEXT NOT NULL, last_scan TEXT, last_run_state TEXT NOT NULL DEFAULT 'idle'
            );
            CREATE TABLE IF NOT EXISTS work (
                work_id TEXT PRIMARY KEY, target TEXT NOT NULL REFERENCES targets(id),
                revision TEXT NOT NULL, snapshot TEXT NOT NULL, kind TEXT NOT NULL,
                subject TEXT NOT NULL, generation INTEGER NOT NULL, phase TEXT NOT NULL,
                action TEXT NOT NULL, priority INTEGER NOT NULL, status TEXT NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0, fence INTEGER NOT NULL DEFAULT 0,
                actor TEXT, lease_until TEXT, available_at TEXT NOT NULL,
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL, request_id TEXT,
                idempotent INTEGER NOT NULL DEFAULT 0, result TEXT, authorization TEXT,
                UNIQUE(target,revision,snapshot,kind,subject,generation,phase)
            );
            CREATE INDEX IF NOT EXISTS work_ready ON work(target,status,available_at,priority);
            CREATE TABLE IF NOT EXISTS claim_requests (
                target TEXT NOT NULL REFERENCES targets(id), request_id TEXT NOT NULL,
                work_id TEXT NOT NULL REFERENCES work(work_id), actor TEXT NOT NULL,
                fence INTEGER NOT NULL, created_at TEXT NOT NULL,
                PRIMARY KEY(target,request_id)
            );
            CREATE TABLE IF NOT EXISTS receipts (
                target TEXT NOT NULL REFERENCES targets(id), kind TEXT NOT NULL,
                subject TEXT NOT NULL, envelope TEXT NOT NULL,
                PRIMARY KEY(target,kind,subject)
            );
            CREATE TABLE IF NOT EXISTS completion_controls (
                target TEXT PRIMARY KEY REFERENCES targets(id), context_sha256 TEXT
            );
            CREATE TABLE IF NOT EXISTS events (
                seq INTEGER PRIMARY KEY AUTOINCREMENT, target TEXT NOT NULL,
                at TEXT NOT NULL, kind TEXT NOT NULL, payload TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS incidents (
                fingerprint TEXT PRIMARY KEY, target TEXT NOT NULL, subject TEXT NOT NULL,
                occurrences INTEGER NOT NULL, last_at TEXT NOT NULL, detail TEXT NOT NULL
            );
            PRAGMA user_version=1;
        """)
        if "authorization" not in {c[1] for c in self.db.execute("PRAGMA table_info(work)")}:
            self.db.execute("ALTER TABLE work ADD COLUMN authorization TEXT")
        self.db.execute("INSERT OR IGNORE INTO claim_requests(target,request_id,work_id,actor,fence,created_at) SELECT target,request_id,work_id,actor,fence,updated_at FROM work WHERE request_id IS NOT NULL AND actor IS NOT NULL")
        for row in self.db.execute("SELECT id FROM targets").fetchall():
            self._register_completion_control(row["id"])

    def _register_completion_control(self, target):
        # Registration is durable even before the first completion is issued.
        # Removing callbacks/configuration on restart cannot select legacy mode.
        context = self.completion_contexts.get(target)
        if self.authorize_action is not None or context is not None:
            digest = completion_context_sha256(context) if context is not None else None
            self.db.execute("INSERT INTO completion_controls(target,context_sha256) VALUES(?,?) "
                            "ON CONFLICT(target) DO UPDATE SET context_sha256=COALESCE(excluded.context_sha256,completion_controls.context_sha256)",
                            (target, digest))

    def _completion_requires_policy(self, target, payload):
        material = {"completion_context_sha256", "gate_receipts", "acceptance_receipts", "approvals",
                    "unresolved_conditions", "stage", "profile", "paths", "record_ids",
                    "authorization", "policy_required", "require_policy"}
        return (self.authorize_action is not None or target in self.completion_contexts or
                bool(self.db.execute("SELECT 1 FROM completion_controls WHERE target=?", (target,)).fetchone()) or
                bool(material & set(payload)))

    def _trusted_completion_context(self, target):
        require(callable(self.authorize_action), "policy-bound completion requires a configured action authorizer")
        require(target in self.completion_contexts, "policy-bound completion requires a trusted completion context")
        return _completion_context(self.completion_contexts[target])

    def _authorize_completion(self, row, state, payload, actor, source_sha256, now):
        if not self._completion_requires_policy(row["id"], payload):
            return {"allowed": True, "valid_until": None, "mode": "authenticated_legacy"}
        context = self._trusted_completion_context(row["id"])
        context_digest = completion_context_sha256(context)
        require(payload.get("completion_context_sha256") == context_digest,
                "completion context binding differs; renew the independent completion receipt")
        request = {"project_id": self.project_id, "target_id": row["id"], "revision": row["revision"],
                   "snapshot": row["snapshot"], "source_sha256": source_sha256, "actor": actor,
                   "action": "release", "implementers": sorted(state["implementers"]),
                   **context, "completion_context_sha256": context_digest}
        for key in ("gate_receipts", "acceptance_receipts", "approvals", "unresolved_conditions"):
            if key in payload:
                request[key] = payload[key]
        decision = self.authorize_action(request, now)
        require(isinstance(decision, dict) and decision.get("allowed") is True,
                "completion authorization denied: " + "; ".join(str(x) for x in decision.get("reasons", []))
                if isinstance(decision, dict) else "invalid completion authorizer response")
        if decision.get("valid_until"):
            require(instant(decision["valid_until"]) > instant(now), "completion authorization expired")
        return decision

    def close(self):
        self.db.close()

    def current_source(self):
        if self.source_observer is None:
            from .verification import source_snapshot
            value = source_snapshot(self.registry.root)["source_sha256"]
        else:
            value = self.source_observer()
        require(isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value),
                "source observer must return a SHA256 digest")
        return value

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    @contextmanager
    def _transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        else:
            self.db.execute("COMMIT")

    def _event(self, target, kind, payload, now):
        self.db.execute("INSERT INTO events(target,at,kind,payload) VALUES(?,?,?,?)",
                        (target, now, kind, canonical(payload).decode()))

    def _target(self, target):
        row = self.db.execute("SELECT * FROM targets WHERE id=?", (target,)).fetchone()
        require(row is not None, "target is not initialized")
        require(row["snapshot"] == self.registry.snapshot,
                "target policy changed; rebase the target to invalidate stale evidence")
        return row, json.loads(row["state"])

    def _save(self, target, state):
        self.db.execute("UPDATE targets SET state=? WHERE id=?", (canonical(state).decode(), target))

    def initialize(self, target_id, revision, implementers, now=None):
        now = utc(now)
        require(target_id in self.registry.continuity["targets"], "unknown target")
        require(isinstance(revision, str) and revision.strip(), "candidate revision required")
        require(isinstance(implementers, list) and implementers and
                all(isinstance(x, str) and x.strip() for x in implementers), "implementers required")
        state = {"schema_version": 1, "target_id": target_id, "revision": revision,
                 "snapshot": self.registry.snapshot, "implementers": sorted(set(implementers)),
                 "items": {}, "audits": {}, "findings": []}
        with self._transaction():
            old = self.db.execute("SELECT * FROM targets WHERE id=?", (target_id,)).fetchone()
            if old:
                require(old["revision"] == revision and old["snapshot"] == self.registry.snapshot,
                        "initialized target binding differs; use rebase")
                require(json.loads(old["state"])["implementers"] == state["implementers"],
                        "initialized target implementers differ")
            else:
                self.db.execute("INSERT INTO targets(id,revision,snapshot,state) VALUES(?,?,?,?)",
                                (target_id, revision, self.registry.snapshot, canonical(state).decode()))
                self._event(target_id, "target_initialized", {"revision": revision}, now)
            self._register_completion_control(target_id)
        return self.sync(target_id, now)

    def rebase(self, target_id, revision, now=None):
        """Explicit candidate/policy change; preserve history, invalidate acceptance."""
        now = utc(now)
        require(isinstance(revision, str) and revision.strip(), "candidate revision required")
        require(target_id in self.registry.continuity["targets"], "unknown target")
        with self._transaction():
            row = self.db.execute("SELECT * FROM targets WHERE id=?", (target_id,)).fetchone()
            require(row is not None, "target is not initialized")
            state = json.loads(row["state"])
            old_binding = {"revision": row["revision"], "snapshot": row["snapshot"]}
            require(old_binding != {"revision": revision, "snapshot": self.registry.snapshot},
                    "rebase requires a changed candidate or policy")
            state.update(revision=revision, snapshot=self.registry.snapshot, items={}, audits={})
            for finding in state["findings"]:
                finding["disposition"] = "open"
                for field in ("reviewer", "evidence_ref", "waiver_ref", "decision_ref", "next_review_at"):
                    finding.pop(field, None)
            self.db.execute("DELETE FROM receipts WHERE target=?", (target_id,))
            self.db.execute("UPDATE work SET status='superseded',fence=fence+1,updated_at=? WHERE target=? AND status!='superseded'",
                            (now, target_id))
            self.db.execute("UPDATE targets SET revision=?,snapshot=?,state=?,last_scan=NULL,last_run_state='idle' WHERE id=?",
                            (revision, self.registry.snapshot, canonical(state).decode(), target_id))
            self._event(target_id, "target_rebased", {"from": old_binding, "revision": revision}, now)
        return self.sync(target_id, now)

    def _expected(self, row, state, kind, subject, source_sha256=None):
        role = "release_authority" if kind == "completion" else "independent_reviewer"
        if kind == "replan":
            role = "governance_owner"
        return {"project_id": self.project_id, "target_id": row["id"], "revision": row["revision"], "snapshot": row["snapshot"],
                "kind": kind, "id": subject, "required_role": role,
                "implementers": state["implementers"], "source_sha256": source_sha256 or self.current_source()}

    def _verify(self, row, state, envelope, now, source_sha256=None):
        require(callable(self.verify_receipt), "authenticated receipt verifier is required")
        require(isinstance(envelope, dict) and isinstance(envelope.get("payload"), dict), "invalid receipt envelope")
        claimed = envelope["payload"]
        kind, subject = claimed.get("kind"), claimed.get("id")
        require(kind in {"obligation", "audit", "finding", "completion", "replan"}
                and isinstance(subject, str) and subject, "invalid receipt subject")
        expected = self._expected(row, state, kind, subject, source_sha256)
        verified = self.verify_receipt(envelope, expected, now)
        require(isinstance(verified, dict) and isinstance(verified.get("payload"), dict), "invalid verifier response")
        payload, actor = verified["payload"], verified.get("actor")
        require(isinstance(actor, str) and actor and payload.get("actor") == actor, "unbound authenticated actor")
        for key, value in expected.items():
            if key not in {"implementers", "required_role"}:
                require(payload.get(key) == value, "stale or mismatched authenticated receipt")
        role = expected["required_role"]
        require(role in verified.get("roles", []), "receipt actor lacks required role")
        require(actor not in state["implementers"], "implementation cannot accept itself")
        return payload, actor

    def _invalidate_observation(self, state, kind, subject):
        if kind == "obligation":
            state["items"][subject] = {"state": "open"}
        elif kind == "audit":
            state["audits"].pop(subject, None)
        elif kind == "finding":
            for item in state["findings"]:
                if item["id"] == subject:
                    item["disposition"] = "open"

    def _finding_identity(self, state, subject, observation):
        current = next((f for f in state["findings"] if f["id"] == subject), None)
        require(current is not None, "unknown finding")
        for field in ("id", "severity", "description", "owner", "paths", "record_ids"):
            require(field not in observation or observation[field] == current.get(field, [] if field in {"paths", "record_ids"} else None),
                    "review cannot change finding identity, severity or scope")
        return current

    def _deferral_entry(self, row, state, envelope, payload, now, source_sha256):
        """Bind a reviewed deferral to a separate authenticated governance grant."""
        kind, subject, obs = payload["kind"], payload["id"], payload.get("observation", {})
        deferred = isinstance(obs, dict) and ((kind == "obligation" and obs.get("state") == "deferred")
                                            or (kind == "finding" and obs.get("disposition") == "deferred"))
        if not deferred:
            return None
        target = self.registry.continuity["targets"][row["id"]]
        if kind == "obligation":
            require(subject in target["optional_ids"], "required obligations cannot be deferred")
            obligation = next(o for o in self.registry.continuity["obligations"] if o["id"] == subject)
            paths, records = obligation.get("paths", []), obligation["record_ids"]
        else:
            finding = self._finding_identity(state, subject, obs)
            require(finding["severity"] == "nonblocking", "blocking or unknown findings cannot be deferred")
            paths, records = finding.get("paths", []), finding.get("record_ids", [])
        require(callable(self.authorize_deferral), "trusted deferral authorizer is required")
        waiver = obs.get("waiver")
        require(isinstance(waiver, dict) and isinstance(waiver.get("payload"), dict),
                "deferral requires an embedded signed governance waiver")
        identifier = obs.get("waiver_ref")
        require(isinstance(identifier, str) and identifier.strip(), "deferral waiver reference required")
        expected = {"project_id": self.project_id, "target_id": row["id"], "revision": row["revision"],
                    "snapshot": row["snapshot"], "source_sha256": source_sha256,
                    "kind": "waiver", "id": identifier, "subject_kind": kind, "subject_id": subject,
                    "implementers": state["implementers"]}
        proof = self.verify_receipt(waiver, expected, now)
        require(isinstance(proof, dict) and isinstance(proof.get("payload"), dict), "invalid waiver verifier response")
        approved, actor = proof["payload"], proof.get("actor")
        require(isinstance(actor, str) and actor and approved.get("actor") == actor,
                "unbound authenticated waiver actor")
        require(set(proof.get("roles", [])) & {"governance_owner", "human"}, "waiver actor lacks governance authority")
        require(actor not in state["implementers"], "implementation cannot waive its own work")
        for key, value in expected.items():
            if key != "implementers":
                require(approved.get(key) == value, "stale or mismatched governance waiver")
        require(isinstance(approved.get("scope"), list) and set(approved["scope"]) == set(paths)
                and isinstance(approved.get("record_ids"), list) and set(approved["record_ids"]) == set(records),
                "waiver does not match the registered subject scope")
        deadline = instant(obs.get("next_review_at"))
        expiries = [instant(approved.get("expires_at")), instant(waiver.get("expires_at")),
                    instant(envelope.get("expires_at"))]
        require(instant(now) < deadline <= min(expiries), "deferral review exceeds its evidence or waiver expiry")
        request = {"project_id": self.project_id, "target_id": row["id"], "revision": row["revision"],
                   "snapshot": row["snapshot"], "source_sha256": source_sha256,
                   "actor": actor, "action": "waive", "implementers": state["implementers"],
                   "profile": approved.get("profile"), "stage": approved.get("target_stage"),
                   "paths": paths, "record_ids": records, "subject_kind": kind, "subject_id": subject}
        for key in ("gate_receipts", "acceptance_receipts", "approvals", "unresolved_conditions"):
            if key in approved:
                request[key] = approved[key]
        return {"key": (kind, subject), "waiver": waiver, "request": request,
                "next_review_at": deadline.isoformat()}

    def _authorize_deferred(self, entry, active_debt, now):
        decision = self.authorize_deferral(entry["request"], now=now,
                                           waivers=[entry["waiver"]], active_debt=active_debt,
                                           approvals=entry["request"].get("approvals", []))
        require(isinstance(decision, dict) and decision.get("allowed") is True,
                "deferral authorization denied: " + "; ".join(str(x) for x in decision.get("reasons", []))
                if isinstance(decision, dict) else "invalid deferral authorizer response")
        require(entry["waiver"]["payload"]["id"] in decision.get("accepted_waiver_ids", []),
                "deferral authorizer did not accept this waiver")
        if decision.get("valid_until"):
            require(instant(decision["valid_until"]) > instant(now), "deferral authorization expired")
            entry["next_review_at"] = min(instant(entry["next_review_at"]), instant(decision["valid_until"])).isoformat()
        return decision

    def _persisted_deferrals(self, row, state, now, source_sha256, skip=None):
        entries = []
        for record in self.db.execute("SELECT * FROM receipts WHERE target=? AND kind IN ('obligation','finding')", (row["id"],)).fetchall():
            if (record["kind"], record["subject"]) == skip:
                continue
            envelope = json.loads(record["envelope"])
            payload, _ = self._verify(row, state, envelope, now, source_sha256)
            entry = self._deferral_entry(row, state, envelope, payload, now, source_sha256)
            if entry:
                entries.append(entry)
        return entries

    def _refresh_receipts(self, row, state, now, source_sha256=None):
        source_sha256 = source_sha256 or self.current_source()
        self._completion_deadlines.pop(row["id"], None)
        authenticated, invalid, deferrals = {}, {}, {}
        records = self.db.execute("SELECT * FROM receipts WHERE target=?", (row["id"],)).fetchall()
        if records:
            require(callable(self.verify_receipt), "persisted evidence requires a configured receipt verifier")
        for record in records:
            saved_payload = json.loads(record["envelope"]).get("payload", {})
            saved = saved_payload.get("observation", {})
            if isinstance(saved, dict) and (saved.get("state") == "deferred" or saved.get("disposition") == "deferred"):
                require(callable(self.authorize_deferral), "persisted deferrals require a configured deferral authorizer")
            if record["kind"] == "completion" and self._completion_requires_policy(row["id"], saved_payload):
                self._trusted_completion_context(row["id"])
        for record in records:
            key = record["kind"], record["subject"]
            try:
                envelope = json.loads(record["envelope"])
                payload, actor = self._verify(row, state, envelope, now, source_sha256)
                require((payload["kind"], payload["id"]) == key, "receipt ledger subject mismatch")
                if key[0] in {"obligation", "audit", "finding"}:
                    require(isinstance(payload.get("observation"), dict), "authenticated observation is missing")
                if key[0] == "finding":
                    self._finding_identity(state, key[1], payload["observation"])
                if key[0] == "completion":
                    decision = self._authorize_completion(row, state, payload, actor, source_sha256, now)
                    if decision.get("valid_until"):
                        self._completion_deadlines[row["id"]] = decision["valid_until"]
                entry = self._deferral_entry(row, state, envelope, payload, now, source_sha256)
                if entry:
                    self._authorize_deferred(entry, [], now)
                    deferrals[key] = entry
                authenticated[key] = (payload, actor)
            except (ValueError, KeyError, TypeError) as exc:
                invalid[key] = str(exc)
        # Evaluate every surviving deferral against the same complete durable
        # ledger. A lower budget cannot be evaded by receipt iteration order.
        for key, entry in deferrals.items():
            try:
                self._authorize_deferred(entry, [other["waiver"] for other_key, other in deferrals.items() if other_key != key], now)
            except (ValueError, KeyError, TypeError) as exc:
                invalid[key] = str(exc)
        for key, reason in invalid.items():
            self.db.execute("DELETE FROM receipts WHERE target=? AND kind=? AND subject=?", (row["id"], *key))
            self._invalidate_observation(state, *key)
            self._event(row["id"], "receipt_invalidated", {"kind": key[0], "id": key[1], "reason": reason}, now)
        valid = set(authenticated) - set(invalid)
        for key in sorted(valid):
            payload, actor = authenticated[key]
            if key[0] in {"obligation", "audit", "finding"}:
                obs = json.loads(canonical(payload["observation"]))
                obs["reviewer"] = actor
                if key in deferrals:
                    obs["next_review_at"] = deferrals[key]["next_review_at"]
                if key[0] == "obligation":
                    for receipt in obs.get("receipts", []):
                        receipt["reviewer"] = actor
                    state["items"][key[1]] = obs
                elif key[0] == "audit":
                    state["audits"][key[1]] = obs
                else:
                    current = next((f for f in state["findings"] if f["id"] == key[1]), None)
                    if current is not None:
                        current.update(obs, id=key[1])
        # Database state does not replace a receipt: only authenticated claims count.
        for key, obs in list(state["items"].items()):
            if obs.get("state") in {"accepted", "deferred", "rejected"} and ("obligation", key) not in valid:
                self._invalidate_observation(state, "obligation", key)
        for key in list(state["audits"]):
            if ("audit", key) not in valid:
                self._invalidate_observation(state, "audit", key)
        for item in state["findings"]:
            if item.get("disposition") != "open" and ("finding", item["id"]) not in valid:
                self._invalidate_observation(state, "finding", item["id"])
        completion = self.db.execute("SELECT envelope FROM receipts WHERE target=? AND kind='completion' AND subject=?", (row["id"], row["id"])).fetchone()
        if completion and json.loads(completion["envelope"])["payload"].get("observation_digest") != observation_digest(state):
            self.db.execute("DELETE FROM receipts WHERE target=? AND kind='completion'", (row["id"],))
            valid.discard(("completion", row["id"]))
            self._event(row["id"], "completion_invalidated", {"reason": "observations_changed"}, now)
        if ("completion", row["id"]) not in valid:
            self._completion_deadlines.pop(row["id"], None)
        return valid

    def _insert_work(self, row, kind, subject, phase, action, priority, now, *, generation=None):
        previous = self.db.execute("SELECT * FROM work WHERE target=? AND revision=? AND snapshot=? AND kind=? AND subject=? ORDER BY generation DESC,created_at DESC",
                                  (row["id"], row["revision"], row["snapshot"], kind, subject)).fetchall()
        if generation is None:
            if any(w["status"] in {"queued", "retry", "running", "awaiting_evidence", "blocked", "blocked_profile", "waiting_dependencies"} for w in previous):
                return None
            generation = max((w["generation"] for w in previous), default=0) + 1
        identity = [row["id"], row["revision"], row["snapshot"], kind, subject, generation, phase]
        work_id = digest(identity)
        self.db.execute("INSERT OR IGNORE INTO work(work_id,target,revision,snapshot,kind,subject,generation,phase,action,priority,status,available_at,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,'queued',?,?,?)",
                        (work_id, row["id"], row["revision"], row["snapshot"], kind, subject, generation, phase, action, priority, now, now, now))
        return work_id

    def _investigate(self, row, work, reason, now):
        if work["phase"] != "investigate":
            self._insert_work(row, work["kind"], work["subject"], "investigate", reason,
                              110, now, generation=work["generation"])

    def _expire(self, row, now):
        self.db.execute("UPDATE work SET status='queued',updated_at=? WHERE target=? AND status='blocked_profile' AND available_at<=?", (now, row["id"], now))
        expired = self.db.execute("SELECT * FROM work WHERE target=? AND status='running' AND lease_until<=?", (row["id"], now)).fetchall()
        for work in expired:
            retry = bool(work["idempotent"]) and work["attempts"] < self.max_attempts
            status = "retry" if retry else "blocked"
            self.db.execute("UPDATE work SET status=?,fence=fence+1,available_at=?,updated_at=?,result=? WHERE work_id=?",
                            (status, later(now, self.retry_delay_s), now,
                             canonical({"status": "uncertain", "reason": "lease_expired"}).decode(), work["work_id"]))
            if not retry:
                self._investigate(row, work, "investigate_uncertain_execution", now)
            self._event(row["id"], "lease_expired", {"work_id": work["work_id"], "status": status}, now)
        overdue = self.db.execute("SELECT * FROM work WHERE target=? AND status='awaiting_evidence' AND available_at<=?", (row["id"], now)).fetchall()
        for work in overdue:
            self.db.execute("UPDATE work SET status='blocked',available_at=?,updated_at=?,result=? WHERE work_id=?",
                            (later(now, self.review_interval_s), now,
                             canonical({"status": "error", "reason": "missing_authenticated_evidence"}).decode(), work["work_id"]))
            self._investigate(row, work, "investigate_missing_review_evidence", now)
            self._event(row["id"], "evidence_deadline_expired", {"work_id": work["work_id"]}, now)
        for work in self.db.execute("SELECT * FROM work WHERE target=? AND status='blocked' AND available_at<=?", (row["id"], now)).fetchall():
            self.db.execute("UPDATE work SET available_at=?,updated_at=? WHERE work_id=?", (later(now, self.review_interval_s), now, work["work_id"]))
            self._event(row["id"], "blocked_work_review_due", {"work_id": work["work_id"]}, now)

    def _eligible_subjects(self, report, target):
        subjects = {(a["kind"], a["id"]) for a in report["all_candidate_actions"]}
        if report["status"] == "structurally_ready_for_trusted_review":
            subjects.add(("completion", target))
        return subjects

    def _refresh_work_dependencies(self, row, report, now, source_sha256):
        eligible = self._eligible_subjects(report, row["id"])
        for work in self.db.execute("SELECT * FROM work WHERE target=? AND revision=? AND snapshot=? AND status IN ('queued','retry','running','waiting_dependencies')",
                                    (row["id"], row["revision"], row["snapshot"])).fetchall():
            if work["phase"] == "investigate":
                continue
            current = (work["kind"], work["subject"]) in eligible
            if not current and work["status"] in {"queued", "retry"}:
                self.db.execute("UPDATE work SET status='waiting_dependencies',updated_at=? WHERE work_id=?", (now, work["work_id"]))
            elif not current and work["status"] == "running":
                authorization = json.loads(work["authorization"] or "{}")
                if work["phase"] in {"implement", "finding"} and authorization.get("source_sha256") != source_sha256:
                    continue  # Implementation may edit; its exit still cannot accept anything.
                self.db.execute("UPDATE work SET status='blocked',fence=fence+1,available_at=?,updated_at=?,result=? WHERE work_id=?",
                                (later(now, self.review_interval_s), now, canonical({"status": "uncertain", "reason": "dependencies_changed"}).decode(), work["work_id"]))
                self._investigate(row, work, "investigate_changed_dependencies", now)
                self._event(row["id"], "claim_dependency_invalidated", {"work_id": work["work_id"]}, now)
            elif current and work["status"] == "waiting_dependencies":
                self.db.execute("UPDATE work SET status=?,updated_at=? WHERE work_id=?", ("retry" if work["attempts"] else "queued", now, work["work_id"]))

    def _sync_locked(self, target, now):
        row, state = self._target(target)
        source_sha256 = self.current_source()
        valid = self._refresh_receipts(row, state, now, source_sha256)
        self._expire(row, now)
        report = reconcile(self.registry, target, row["revision"], now, state, include_all_candidates=True)
        self._refresh_work_dependencies(row, report, now, source_sha256)
        for action in report["all_candidate_actions"]:
            phase = {"obligation": "implement", "audit": "audit", "finding": "finding"}[action["kind"]]
            self._insert_work(row, action["kind"], action["id"], phase, action["action"], action["priority"], now)
        ready = report["status"] == "structurally_ready_for_trusted_review"
        completed = ready and ("completion", target) in valid
        run_state = "completed" if completed else "idle" if row["last_run_state"] == "completed" else row["last_run_state"]
        self.db.execute("UPDATE targets SET last_run_state=? WHERE id=?", (run_state, target))
        if ready and not completed:
            self._insert_work(row, "completion", target, "completion", "independent_completion_decision", 120, now)
        self._save(target, state)
        self.db.execute("UPDATE targets SET last_scan=? WHERE id=?", (now, target))
        rows = self.db.execute("SELECT * FROM work WHERE target=? AND revision=? AND snapshot=? AND status NOT IN ('done','superseded') ORDER BY priority DESC,created_at,work_id",
                               (target, row["revision"], row["snapshot"])).fetchall()
        counts = {}
        for work in rows:
            counts[work["status"]] = counts.get(work["status"], 0) + 1
        dispatchable = [dict(w) for w in rows if w["status"] in {"queued", "retry"} and w["available_at"] <= now]
        wakeups = [report["next_wakeup_at"]] if report["next_wakeup_at"] else []
        # Accepted evidence can expire while there are no queued jobs, even
        # after completion. Only use deadlines from envelopes authenticated by
        # this scan; invalid signatures and invalidated completion must not
        # influence the scheduler. Deferral/waiver/grant deadlines also arrive
        # through the reconciled review schedule above.
        for receipt in self.db.execute("SELECT kind,subject,envelope FROM receipts WHERE target=?", (target,)):
            if (receipt["kind"], receipt["subject"]) not in valid:
                continue
            expires = json.loads(receipt["envelope"]).get("expires_at")
            if expires is not None:
                deadline = instant(expires)
                require(deadline > instant(now), "authenticated receipt has expired")
                wakeups.append(deadline.isoformat())
        if ("completion", target) in valid and target in self._completion_deadlines:
            wakeups.append(self._completion_deadlines[target])
        wakeups.extend(w["lease_until"] for w in rows if w["status"] == "running")
        wakeups.extend(w["available_at"] for w in rows if w["status"] in {"retry", "queued"} and w["available_at"] > now)
        wakeups.extend(w["available_at"] for w in rows if w["status"] in {"awaiting_evidence", "blocked", "blocked_profile"})
        debt = [{"kind": kind, "id": subject, "waiver_id": obs["waiver_ref"],
                 "risk": obs["waiver"]["payload"]["risk"], "next_review_at": obs["next_review_at"]}
                for kind, subject, obs in [("obligation", key, value) for key, value in state["items"].items() if value.get("state") == "deferred"]
                + [("finding", item["id"], item) for item in state["findings"] if item.get("disposition") == "deferred"]]
        state_name = "completed" if completed else "active" if dispatchable else "waiting" if wakeups else "blocked"
        if run_state == "paused_budget" and state_name == "active":
            state_name = "paused_budget"
        require(self.current_source() == source_sha256, "source changed during reconciliation; rescan the target")
        return {"target_id": target, "revision": row["revision"], "snapshot": row["snapshot"], "source_sha256": source_sha256,
                "status": state_name, "program_completion_authorized": completed,
                "completion_policy_mode": "policy_required" if self._completion_requires_policy(target, {}) else "authenticated_legacy",
                "evidence_authenticated": bool(valid), "structural": report,
                "queue_counts": counts, "dispatchable": dispatchable,
                "active_debt": {"count": len(debt), "risk": sum(item["risk"] for item in debt), "items": debt},
                "blocked_work": [dict(w) for w in rows if w["status"] in {"blocked", "blocked_profile", "awaiting_evidence", "waiting_dependencies"}],
                "next_wakeup_at": min(wakeups) if wakeups else None, "last_scan": now,
                "last_run_state": run_state}

    def sync(self, target_id, now=None):
        now = utc(now)
        with self._transaction():
            result = self._sync_locked(target_id, now)
            self._event(target_id, "reconciled", {"status": result["status"], "queue_counts": result["queue_counts"]}, now)
            return result

    def status(self, target_id, now=None):
        """Evaluate current receipts/leases without advancing the scan heartbeat."""
        now = utc(now)
        self.db.execute("BEGIN IMMEDIATE")
        try:
            row, _ = self._target(target_id)
            result = self._sync_locked(target_id, now)
            result.update(last_scan=row["last_scan"], evaluated_at=now, read_only=True)
            return result
        finally:
            self.db.execute("ROLLBACK")

    def observations(self, target_id):
        return self._target(target_id)[1]

    def claim(self, target_id, actor, lease_s=60, now=None, *, kinds=None, phases=None,
              request_id=None, idempotent=False, scope=None, work_id=None):
        now = utc(now)
        positive(lease_s, "lease duration")
        require(isinstance(actor, str) and actor.strip(), "claim actor required")
        request_id = request_id or uuid.uuid4().hex
        with self._transaction():
            report = self._sync_locked(target_id, now)
            row, state = self._target(target_id)
            prior_request = self.db.execute("SELECT * FROM claim_requests WHERE target=? AND request_id=?", (target_id, request_id)).fetchone()
            prior = self.db.execute("SELECT * FROM work WHERE work_id=?", (prior_request["work_id"],)).fetchone() if prior_request else None
            if prior:
                require(prior_request["actor"] == actor, "claim request belongs to another actor")
                require(work_id is None or work_id == prior["work_id"], "claim request belongs to different work")
                require(prior_request["fence"] == prior["fence"], "claim request is no longer live; use a new request ID")
                self._live_claim(dict(prior), now)
                return dict(prior)
            candidates = self.db.execute("SELECT * FROM work WHERE target=? AND revision=? AND snapshot=? AND status IN ('queued','retry') AND available_at<=? ORDER BY priority DESC,created_at,work_id",
                                         (target_id, row["revision"], row["snapshot"], now)).fetchall()
            for work in candidates:
                if work_id is not None and work["work_id"] != work_id:
                    continue
                if kinds is not None and work["kind"] not in kinds:
                    continue
                if phases is not None and work["phase"] not in phases:
                    continue
                if work["phase"] in {"review", "audit", "completion"} and actor in state["implementers"]:
                    continue
                request = self._authorization_request(row, state, work, actor, scope)
                require(request["source_sha256"] == report["source_sha256"], "source changed before claim; reconcile again")
                capacity = request["max_concurrency"]
                require(type(capacity) is int and capacity > 0, "invalid actor concurrency limit")
                active = self.db.execute("SELECT COUNT(*) FROM work WHERE actor=? AND status='running' AND lease_until>?", (actor, now)).fetchone()[0]
                if active >= capacity:
                    continue
                require(callable(self.authorize_action), "trusted action authorizer is required for dispatch")
                try:
                    self._authorize(request, now)
                except ValueError as exc:
                    self._event(target_id, "work_dispatch_denied", {"work_id": work["work_id"], "actor": actor, "reason": str(exc)}, now)
                    continue
                self.db.execute("UPDATE work SET status='running',actor=?,attempts=attempts+1,fence=fence+1,lease_until=?,updated_at=?,request_id=?,idempotent=?,authorization=? WHERE work_id=?",
                                (actor, later(now, lease_s), now, request_id, int(bool(idempotent)), canonical(request).decode(), work["work_id"]))
                # Investigation receives execute authority in this local host,
                # not an OS-enforced read-only capability. Conservatively keep
                # that principal outside independent acceptance as well.
                if work["phase"] in {"implement", "finding", "investigate"} and actor not in state["implementers"]:
                    state["implementers"].append(actor)
                    state["implementers"].sort()
                    self._save(target_id, state)
                self.db.execute("UPDATE targets SET last_run_state='running' WHERE id=?", (target_id,))
                claimed = dict(self.db.execute("SELECT * FROM work WHERE work_id=?", (work["work_id"],)).fetchone())
                self.db.execute("INSERT INTO claim_requests(target,request_id,work_id,actor,fence,created_at) VALUES(?,?,?,?,?,?)",
                                (target_id, request_id, work["work_id"], actor, claimed["fence"], now))
                self._event(target_id, "work_claimed", {"work_id": work["work_id"], "actor": actor, "fence": claimed["fence"]}, now)
                return claimed
        return None

    def _authorization_request(self, row, state, work, actor, scope):
        scope = scope or {}
        require(isinstance(scope, dict), "dispatch scope must be an object")
        action = "review" if work["phase"] in {"review", "audit"} else "release" if work["phase"] == "completion" else "execute"
        records = next((o["record_ids"] for o in self.registry.continuity["obligations"] if o["id"] == work["subject"]), [])
        implementers = set(state["implementers"])
        if work["phase"] in {"implement", "finding", "investigate"}:
            implementers.add(actor)
        request = {"project_id": self.project_id, "target_id": row["id"], "revision": row["revision"],
                   "snapshot": row["snapshot"], "actor": actor, "action": action,
                   "implementers": sorted(implementers), "paths": scope.get("paths", []),
                   "record_ids": sorted(set(records) | set(scope.get("record_ids", []))), "profile": scope.get("risk_profile", "standard"),
                   "stage": scope.get("stage", "local"), "work_id": work["work_id"],
                   "phase": work["phase"], "argv": scope.get("argv", []),
                   "max_concurrency": scope.get("max_concurrency", 1), "source_sha256": self.current_source()}
        require("source_sha256" not in scope or scope["source_sha256"] == request["source_sha256"], "stale execution profile source")
        if work["phase"] == "completion":
            context = self._trusted_completion_context(row["id"])
            request.update(context, completion_context_sha256=completion_context_sha256(context))
        for key in ("gate_receipts", "acceptance_receipts", "unresolved_conditions", "approvals", "model_binding"):
            if key in scope:
                request[key] = scope[key]
        return request

    def _authorize(self, request, now):
        require(callable(self.authorize_action), "trusted action authorizer is required for dispatch")
        decision = self.authorize_action(request, now)
        require(isinstance(decision, dict) and decision.get("allowed") is True,
                "dispatch authorization denied: " + "; ".join(str(x) for x in decision.get("reasons", [])) if isinstance(decision, dict) else "invalid action authorizer response")
        return decision

    def _live_claim(self, claim, now):
        require(isinstance(claim, dict), "invalid claim")
        work = self.db.execute("SELECT * FROM work WHERE work_id=?", (claim.get("work_id"),)).fetchone()
        require(work is not None and work["status"] == "running" and
                work["actor"] == claim.get("actor") and work["fence"] == claim.get("fence")
                and work["lease_until"] > now, "stale, expired or fenced claim")
        row, state = self._target(work["target"])
        require(work["revision"] == row["revision"] and work["snapshot"] == row["snapshot"], "stale claim binding")
        source_sha256 = self.current_source()
        self._refresh_receipts(row, state, now, source_sha256)
        current = reconcile(self.registry, row["id"], row["revision"], now, state, include_all_candidates=True)
        authorization = json.loads(work["authorization"] or "{}")
        implementation_changed = work["phase"] in {"implement", "finding"} and authorization.get("source_sha256") != source_sha256
        require(implementation_changed or work["phase"] == "investigate" or (work["kind"], work["subject"]) in self._eligible_subjects(current, row["id"]),
                "claim dependencies are no longer accepted")
        require(work["authorization"] is not None, "claim is missing its dispatch authorization")
        require(work["phase"] not in {"review", "audit", "completion"}
                or work["actor"] not in state["implementers"],
                "claim actor is no longer independent of implementation")
        # Independence can change while a lease is live: an approver or reviewer
        # may subsequently take implementation/investigation work. Re-evaluate
        # against the current participants. Request-bound protected approvals
        # then require renewal if that binding changed.
        self._authorize({**authorization, "implementers": state["implementers"]}, now)
        require(self.current_source() == source_sha256, "source changed while checking the claim")
        return work

    def heartbeat(self, claim, lease_s=60, now=None):
        now = utc(now)
        positive(lease_s, "lease duration")
        with self._transaction():
            work = self._live_claim(claim, now)
            until = later(now, lease_s)
            self.db.execute("UPDATE work SET lease_until=?,updated_at=? WHERE work_id=?", (until, now, work["work_id"]))
            return {**dict(work), "lease_until": until}

    def _failure(self, row, work, result, now, trusted_signal=None):
        # Exit status and timeout are observations, not a causal diagnosis. Only
        # the trusted host adapter may supply a signal; worker result fields do
        # not acquire routing authority by naming one.
        signal = trusted_signal if trusted_signal is not None else "unknown"
        fingerprint = digest([row["id"], row["revision"], row["snapshot"], work["kind"], work["subject"],
                              work["phase"], signal, result["status"], result.get("reason"), result.get("exit_code")])
        route = self.registry.route("L3B", signal, work["attempts"])
        detail = {"fingerprint": fingerprint, "signal": signal, "route": route,
                  "work_id": work["work_id"], "status": result["status"]}
        self.db.execute("INSERT INTO incidents(fingerprint,target,subject,occurrences,last_at,detail) VALUES(?,?,?,1,?,?) ON CONFLICT(fingerprint) DO UPDATE SET occurrences=occurrences+1,last_at=excluded.last_at,detail=excluded.detail",
                        (fingerprint, row["id"], work["subject"], now, canonical(detail).decode()))
        occurrences = self.db.execute("SELECT occurrences FROM incidents WHERE fingerprint=?", (fingerprint,)).fetchone()[0]
        if occurrences >= self.max_attempts:
            _, state = self._target(row["id"])
            finding_id = "INC-" + fingerprint[:16]
            if not any(f["id"] == finding_id for f in state["findings"]):
                state["findings"].append({"id": finding_id, "severity": "nonblocking", "disposition": "open",
                    "owner": "governance_owner",
                    "description": "Review recurring failure " + fingerprint +
                                   ". Consider repair, reuse, consolidation or retirement before adding a control."})
                self._save(row["id"], state)
                self._event(row["id"], "codification_proposed", {"id": finding_id, "fingerprint": fingerprint}, now)
        retry = route["auto_eligible"] and work["attempts"] < self.max_attempts and bool(work["idempotent"])
        self.db.execute("UPDATE work SET status=?,available_at=?,updated_at=?,result=? WHERE work_id=?",
                        ("retry" if retry else "blocked", later(now, self.retry_delay_s * 2 ** max(0, work["attempts"] - 1)), now,
                         canonical(result).decode(), work["work_id"]))
        if not retry:
            self._investigate(row, work, "investigate_retry_exhaustion" if work["attempts"] >= self.max_attempts else "investigate_failure_before_retry", now)
        self._event(row["id"], "work_failed", detail, now)

    def finish(self, claim, result, now=None, *, trusted_signal=None):
        """Record an execution result; causal signals belong to the trusted host.

        The adapter must establish a signal independently of worker output.
        Missing or unknown causes require investigation even for idempotent jobs.
        """
        now = utc(now)
        require(isinstance(result, dict) and result.get("status") in {"pass", "failed", "timeout", "error", "cancelled"}, "invalid execution result")
        require(trusted_signal is None or isinstance(trusted_signal, str) and trusted_signal.strip(), "invalid trusted causal signal")
        with self._transaction():
            work = self._live_claim(claim, now)
            row, state = self._target(work["target"])
            if result["status"] != "pass":
                self._failure(row, work, result, now, trusted_signal)
            else:
                phase = work["phase"]
                self.db.execute("UPDATE work SET status=?,available_at=?,updated_at=?,result=? WHERE work_id=?",
                                ("done" if phase in {"implement", "finding"} else "awaiting_evidence", later(now, self.review_interval_s), now, canonical(result).decode(), work["work_id"]))
                if phase in {"implement", "finding"}:
                    self._insert_work(row, work["kind"], work["subject"], "review", "independent_acceptance_review", work["priority"] + 1, now, generation=work["generation"])
                if "receipt" in result:
                    payload = result["receipt"].get("payload", {}) if isinstance(result["receipt"], dict) else {}
                    require(payload.get("kind") in {work["kind"], "replan"}
                            and (payload.get("id") == work["subject"] or payload.get("kind") == "replan" and payload.get("id") == work["work_id"]),
                            "execution returned a receipt for a different subject")
                    self._ingest_locked(row, state, result["receipt"], now)
                self._event(work["target"], "work_exited", {"work_id": work["work_id"], "phase": phase, "accepted_by_exit": False}, now)
            return self._sync_locked(work["target"], now)

    def _ingest_locked(self, row, state, envelope, now):
        source_sha256 = self.current_source()
        payload, actor = self._verify(row, state, envelope, now, source_sha256)
        self._refresh_receipts(row, state, now, source_sha256)
        kind, subject = payload["kind"], payload["id"]
        obs = payload.get("observation")
        target = self.registry.continuity["targets"][row["id"]]
        if kind == "replan":
            work = self.db.execute("SELECT * FROM work WHERE work_id=? AND target=?", (subject, row["id"])).fetchone()
            require(work is not None and work["revision"] == row["revision"] and work["snapshot"] == row["snapshot"], "unknown replan subject")
            require(isinstance(obs, dict) and isinstance(obs.get("reason"), str) and obs["reason"].strip(), "replan reason required")
            self.db.execute("UPDATE work SET status='superseded',fence=fence+1,updated_at=? WHERE target=? AND revision=? AND snapshot=? AND kind=? AND subject=?",
                            (now, row["id"], row["revision"], row["snapshot"], work["kind"], work["subject"]))
            self._insert_work(row, work["kind"], work["subject"], {"obligation": "implement", "audit": "audit", "finding": "finding", "completion": "completion"}[work["kind"]],
                              "execute_authorized_replan", work["priority"], now)
            self._event(row["id"], "replan_authorized", {"work_id": subject, "actor": actor,
                        "authorization_sha256": digest(envelope), "envelope": envelope}, now)
            return
        if kind == "completion":
            require(subject == row["id"], "completion subject must be the target")
            report = reconcile(self.registry, row["id"], row["revision"], now, state)
            require(report["status"] == "structurally_ready_for_trusted_review", "target still has unmet requirements")
            require(payload.get("observation_digest") == report["observation_digest"], "completion observation binding differs")
            self._authorize_completion(row, state, payload, actor, source_sha256, now)
        else:
            require(isinstance(obs, dict), "observation object required")
            obs = json.loads(canonical(obs))
            entry = self._deferral_entry(row, state, envelope, payload, now, source_sha256)
            if entry:
                debt = self._persisted_deferrals(row, state, now, source_sha256, skip=(kind, subject))
                self._authorize_deferred(entry, [other["waiver"] for other in debt], now)
                obs["next_review_at"] = entry["next_review_at"]
            if kind == "obligation":
                require(subject in target["required_ids"] + target["optional_ids"], "unknown obligation")
                require(obs.get("state") in {"accepted", "deferred", "rejected", "open"}, "invalid reviewed obligation state")
                obs["reviewer"] = actor
                for receipt in obs.get("receipts", []):
                    require(isinstance(receipt, dict), "invalid criterion receipt")
                    receipt["reviewer"] = actor
                state["items"][subject] = obs
            elif kind == "audit":
                require(subject in target["audit_ids"], "unknown audit")
                obs["reviewer"] = actor
                state["audits"][subject] = obs
            else:
                current = self._finding_identity(state, subject, obs)
                current.update(obs, reviewer=actor, id=subject)
            if entry:
                self._event(row["id"], "deferral_authorized", {"kind": kind, "id": subject,
                            "waiver_id": obs["waiver_ref"], "envelope": envelope}, now)
        reconcile(self.registry, row["id"], row["revision"], now, state)
        require(self.current_source() == source_sha256, "source changed while ingesting evidence")
        self.db.execute("INSERT INTO receipts(target,kind,subject,envelope) VALUES(?,?,?,?) ON CONFLICT(target,kind,subject) DO UPDATE SET envelope=excluded.envelope",
                        (row["id"], kind, subject, canonical(envelope).decode()))
        self.db.execute("UPDATE work SET status='done',fence=fence+1,updated_at=? WHERE target=? AND revision=? AND snapshot=? AND kind=? AND subject=? AND status!='superseded'",
                        (now, row["id"], row["revision"], row["snapshot"], kind, subject))
        self._save(row["id"], state)
        self._event(row["id"], "receipt_ingested", {"kind": kind, "id": subject, "actor": actor}, now)

    def ingest(self, target_id, envelope, now=None):
        now = utc(now)
        self._target(target_id)
        self._register_completion_control(target_id)
        with self._transaction():
            row, state = self._target(target_id)
            self._ingest_locked(row, state, envelope, now)
            return self._sync_locked(target_id, now)

    def add_finding(self, target_id, finding, actor, now=None):
        now = utc(now)
        require(isinstance(finding, dict) and isinstance(finding.get("id"), str) and finding["id"], "finding ID required")
        require(isinstance(actor, str) and actor, "discovery actor required")
        with self._transaction():
            row, state = self._target(target_id)
            require(not any(f["id"] == finding["id"] for f in state["findings"]), "finding already registered")
            item = {k: finding[k] for k in ("id", "severity", "description", "owner")}
            for field in ("paths", "record_ids"):
                if field in finding:
                    values = finding[field]
                    require(isinstance(values, list) and all(isinstance(value, str) and value.strip() for value in values)
                            and len(values) == len(set(values)), "invalid finding scope")
                    item[field] = list(values)
            item["disposition"] = "open"
            state["findings"].append(item)
            reconcile(self.registry, target_id, row["revision"], now, state)
            self._save(target_id, state)
            self.db.execute("DELETE FROM receipts WHERE target=? AND kind='completion'", (target_id,))
            self._event(target_id, "finding_discovered", {"id": item["id"], "actor": actor}, now)
            return self._sync_locked(target_id, now)

    def events(self, target_id, after=0, limit=100):
        require(type(limit) is int and 0 < limit <= 1000 and type(after) is int and after >= 0, "invalid event page")
        return [{**dict(row), "payload": json.loads(row["payload"])} for row in self.db.execute(
            "SELECT * FROM events WHERE target=? AND seq>? ORDER BY seq LIMIT ?", (target_id, after, limit)).fetchall()]

    def health(self, target_id, now=None, max_scan_age_s=120):
        now = utc(now)
        positive(max_scan_age_s, "scan age")
        row, _ = self._target(target_id)
        age = None if row["last_scan"] is None else (instant(now) - instant(row["last_scan"])).total_seconds()
        expired = self.db.execute("SELECT COUNT(*) FROM work WHERE target=? AND status='running' AND lease_until<=?", (target_id, now)).fetchone()[0]
        return {"target_id": target_id, "status": "healthy" if age is not None and 0 <= age <= max_scan_age_s and not expired else "stale",
                "last_successful_scan": row["last_scan"], "scan_age_s": age, "expired_leases": expired,
                "watchdog_independent": False}

    def run_once(self, target_id, profiles, actor="runner", now=None):
        explicit_clock = now is not None
        tick_started = time.monotonic()
        now = utc(now)
        report = self.sync(target_id, now)
        require(isinstance(profiles, dict), "execution profiles must be an object")
        for work in report["dispatchable"]:
            profile = profiles.get(work["phase"])
            if profile is None:
                continue
            require(isinstance(profile, dict), "execution phase must be an object")
            configured_timeout = profile.get("timeout_s", 60)
            positive(configured_timeout, "profile timeout")
            is_model = (profile.get("execution_kind") == "model" or
                        any(profile.get(key) is not None for key in ("model", "model_id", "model_request")) or
                        profile.get("task_class", "D0") != "D0")
            if is_model:
                require(callable(self.profile_resolver), "model execution requires a qualified profile resolver")
                resolved = self.profile_resolver(work, self.observations(target_id), now)
                if resolved is None:
                    with self._transaction():
                        self.db.execute("UPDATE work SET status='blocked_profile',available_at=?,updated_at=? WHERE work_id=? AND status IN ('queued','retry')",
                                        (later(now, self.review_interval_s), now, work["work_id"]))
                        self._event(target_id, "model_profile_unavailable", {"work_id": work["work_id"]}, now)
                    continue
                require(isinstance(resolved, dict) and isinstance(resolved.get("model_binding"), dict)
                        and resolved["model_binding"].get("profile_digest"), "resolved model qualification binding required")
                profile = {**resolved, "timeout_s": min(resolved.get("timeout_s", configured_timeout), configured_timeout)}
            require(isinstance(profile, dict) and isinstance(profile.get("argv"), list) and profile["argv"]
                    and all(isinstance(a, str) and a for a in profile["argv"]), "profile argv required")
            timeout = profile.get("timeout_s", 60)
            positive(timeout, "profile timeout")
            worker = profile.get("actor", actor)
            claim = self.claim(target_id, worker, timeout + 10, now, phases=[work["phase"]],
                               idempotent=profile.get("idempotent", False), scope=profile, work_id=work["work_id"])
            if claim is None:
                continue
            from .verification import _execute
            run_dir = Path(tempfile.mkdtemp(prefix="xdg-work-", dir=self.db_path.parent))
            task_path = run_dir / "task.json"
            task = {"schema_version": 1, "claim": claim, "state": self.observations(target_id),
                    "source_sha256": self.current_source(), "completion_by_worker_exit": False}
            task["obligation"] = next((o for o in self.registry.continuity["obligations"] if o["id"] == claim["subject"]), None)
            task["audit"] = next((a for a in self.registry.continuity["audits"] if a["id"] == claim["subject"]), None)
            task["finding"] = next((f for f in task["state"]["findings"] if f["id"] == claim["subject"]), None)
            task["authorization"] = json.loads(claim["authorization"])
            task_path.write_bytes(canonical(task) + b"\n")
            argv = [str(task_path) if a == "{task_file}" else sys.executable if a == "{python}" else a for a in profile["argv"]]
            source_before = self.current_source() if claim["phase"] == "investigate" else None
            result = _execute(argv, Path(self.registry.root).resolve(), run_dir / "stdout.log", run_dir / "stderr.log", timeout)
            result.update(argv=argv, output_dir=str(run_dir))
            if source_before is not None:
                source_after = self.current_source()
                if source_after != source_before:
                    # A parallel writer may be responsible. Preserve all edits
                    # and the observed boundary, but do not accept an unstable
                    # investigation or ingest a receipt from its stdout.
                    result.update(execution_status=result["status"], status="error",
                                  reason="investigation_source_changed",
                                  source_before_sha256=source_before, source_after_sha256=source_after)
            if "model_binding" in profile:
                result["model_binding"] = profile["model_binding"]
            if result["status"] == "pass":
                output = (run_dir / "stdout.log").read_text(encoding="utf-8", errors="replace").strip()
                if output:
                    try:
                        value = json.loads(output)
                        if isinstance(value, dict) and "receipt" in value:
                            result["receipt"] = value["receipt"]
                    except json.JSONDecodeError:
                        pass  # Logs are allowed; they never establish acceptance.
            finished = later(now, time.monotonic() - tick_started) if explicit_clock else utc()
            try:
                state = self.finish(claim, result, finished)
            except ValueError as exc:
                # Invalid signed output is an execution failure, not a lost claim.
                result = {**result, "status": "error", "reason": "invalid_receipt", "error": str(exc)}
                result.pop("receipt", None)
                state = self.finish(claim, result, finished)
            return {"executed": True, "work_id": claim["work_id"], "phase": claim["phase"], "result": result, "target": state}
        return {"executed": False, "reason": "no_matching_ready_profile", "target": self.sync(target_id, now)}

    def run(self, target_id, profiles, actor="runner", *, max_steps=10, max_seconds=60, poll_s=1):
        require(type(max_steps) is int and max_steps > 0, "invalid step budget")
        positive(max_seconds, "run budget")
        positive(poll_s, "poll interval")
        started, executed = time.monotonic(), 0
        with self._transaction():
            self._target(target_id)
            self.db.execute("UPDATE targets SET last_run_state='running' WHERE id=?", (target_id,))
        while executed < max_steps and time.monotonic() - started < max_seconds:
            remaining = max_seconds - (time.monotonic() - started)
            bounded = {name: {**profile, "timeout_s": min(profile.get("timeout_s", 60), remaining)} for name, profile in profiles.items()}
            step = self.run_once(target_id, bounded, actor)
            if step["executed"]:
                executed += 1
                continue
            report = step["target"]
            if report["status"] in {"completed", "blocked"} or not report["next_wakeup_at"]:
                return {"status": report["status"], "executed_steps": executed, "target": report}
            delay = max(0, (instant(report["next_wakeup_at"]) - datetime.now(timezone.utc)).total_seconds())
            time.sleep(min(poll_s, delay, max(0, max_seconds - (time.monotonic() - started))))
        now = utc()
        final = self.status(target_id, now)
        if final["status"] == "completed":
            return {"status": "completed", "executed_steps": executed, "target": final}
        with self._transaction():
            self.db.execute("UPDATE targets SET last_run_state='paused_budget' WHERE id=?", (target_id,))
            self._event(target_id, "run_paused_budget", {"executed_steps": executed, "max_steps": max_steps, "max_seconds": max_seconds}, now)
        return {"status": "paused_budget", "executed_steps": executed, "target": self.sync(target_id, now)}
