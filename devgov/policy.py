"""Local evidence authentication and deterministic scoped policy decisions.

The trust directory belongs to the invoking host, outside the candidate checkout.
HMAC establishes the configured local principal, not semantic truth or isolation
against another process with access to that principal's signing key.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import fnmatch
import hashlib
import hmac
import os
from pathlib import Path, PurePosixPath
import re
import secrets

from .core import canonical, read_json, require
from .continuity import instant, nonblank
from .l0 import assess_l0, rules
from .norms import (assess_norms, norm_inventory, pending_norm_assessment,
                    validate_norm_acceptance_payload)


ROLES = {"human", "resident_agent", "orchestrator", "worker", "runner",
         "policy_engine", "specification_owner", "governance_owner",
         "independent_reviewer", "release_authority", "machine_reconciler"}
KIND_ROLES = {
    "obligation": {"independent_reviewer"}, "audit": {"independent_reviewer"},
    "finding": {"independent_reviewer"}, "completion": {"release_authority"},
    "waiver": {"governance_owner", "human"},
    "model_evaluation": {"independent_reviewer"},
    "verification": {"runner", "independent_reviewer"},
    "authorization": {"human", "governance_owner", "specification_owner"},
    "replan": {"human", "governance_owner"},
    "norm_acceptance": {"independent_reviewer"},
}
REVIEW_KINDS = {"obligation", "audit", "finding", "model_evaluation", "waiver", "authorization", "replan",
                "norm_acceptance"}
ENVELOPE_FIELDS = {"schema_version", "algorithm", "key_id", "actor", "issued_at",
                   "expires_at", "payload_sha256", "payload", "signature"}
HEX256 = re.compile(r"[0-9a-f]{64}\Z")
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def _time(now=None):
    return instant(now) if now is not None else datetime.now(timezone.utc)


def _names(value, label, allow_empty=False):
    require(isinstance(value, list) and (allow_empty or value) and
            all(nonblank(x) for x in value) and len(value) == len(set(value)),
            f"invalid {label}")
    return value


def _private_write(path, content):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(content)
        stream.flush()
        os.fsync(stream.fileno())


class EvidenceAuthority:
    """A selected host trust store; candidate data cannot add principals or roles."""

    def __init__(self, trust_dir, candidate_root=None):
        self.root = Path(trust_dir).expanduser().resolve()
        if candidate_root is not None:
            require(not self.root.is_relative_to(Path(candidate_root).resolve()),
                    "trust store must be outside the candidate checkout")
        self.config = read_json(self.root / "trust.json")
        require(type(self.config.get("schema_version")) is int and self.config["schema_version"] == 1 and
                nonblank(self.config.get("project_id")), "invalid trust store")
        require(isinstance(self.config.get("principals"), dict) and self.config["principals"],
                "empty trust principals")
        for actor, row in self.config["principals"].items():
            require(isinstance(actor, str) and IDENTIFIER.fullmatch(actor) and isinstance(row, dict),
                    "invalid principal")
            require(set(_names(row["roles"], "principal roles")) <= ROLES, "unknown principal role")
            _names(row["targets"], "principal targets")
            require(isinstance(row.get("key_id"), str) and IDENTIFIER.fullmatch(row["key_id"]),
                    "invalid principal key ID")
            require(type(row.get("active", True)) is bool, "invalid principal active flag")

    @classmethod
    def create(cls, trust_dir, project_id, principals, candidate_root=None):
        """Explicit host administration. Never called from candidate receipt input."""
        require(nonblank(project_id) and isinstance(principals, dict) and principals,
                "project and principals required")
        root = Path(trust_dir).expanduser().resolve()
        if candidate_root is not None:
            require(not root.is_relative_to(Path(candidate_root).resolve()),
                    "trust store must be outside the candidate checkout")
        require(not root.exists(), "trust directory already exists; refusing to replace keys")
        normalized = {}
        for actor, row in principals.items():
            require(isinstance(actor, str) and IDENTIFIER.fullmatch(actor) and isinstance(row, dict),
                    "invalid principal")
            roles = _names(row.get("roles"), "principal roles")
            require(set(roles) <= ROLES, "unknown principal role")
            targets = _names(row.get("targets", ["*"]), "principal targets")
            normalized[actor] = {"roles": roles, "targets": targets,
                                 "key_id": secrets.token_hex(16), "active": True}
        root.mkdir(parents=True, mode=0o700)
        (root / "keys").mkdir(mode=0o700)
        for row in normalized.values():
            _private_write(root / "keys" / (row["key_id"] + ".key"), secrets.token_bytes(32))
        _private_write(root / "trust.json", canonical({"schema_version": 1,
                       "project_id": project_id, "principals": normalized}) + b"\n")
        return cls(root, candidate_root)

    def _principal(self, actor):
        # Reload host-controlled grants so a long-lived controller observes key
        # rotation or revocation before accepting another receipt.
        self.config = EvidenceAuthority(self.root).config
        require(isinstance(actor, str) and actor in self.config["principals"], "unknown evidence principal")
        row = self.config["principals"][actor]
        require(row.get("active", True), "revoked evidence principal")
        path = self.root / "keys" / (row["key_id"] + ".key")
        require(not path.is_symlink() and path.resolve().is_relative_to(self.root), "invalid key location")
        key = path.read_bytes()
        require(len(key) >= 32, "signing key must contain at least 256 bits")
        return row, key

    def _payload(self, payload, actor, principal):
        require(isinstance(payload, dict), "evidence payload must be an object")
        for name in ("project_id", "target_id", "revision", "snapshot", "kind", "id", "actor"):
            require(nonblank(payload.get(name)), f"missing evidence binding: {name}")
        require(payload["actor"] == actor and payload["project_id"] == self.config["project_id"],
                "evidence principal or project mismatch")
        require(payload["kind"] in KIND_ROLES, "unknown evidence kind")
        require(set(principal["roles"]) & KIND_ROLES[payload["kind"]], "principal cannot issue this evidence kind")
        require("*" in principal["targets"] or payload["target_id"] in principal["targets"],
                "principal target out of scope")
        for name in ("source_sha256", "evidence_sha256", "profile_digest"):
            if name in payload:
                require(isinstance(payload[name], str) and HEX256.fullmatch(payload[name]),
                        f"invalid evidence digest: {name}")
        if "evaluator_actor" in payload:
            require(payload["evaluator_actor"] == actor, "evaluator principal mismatch")
        if payload["kind"] == "norm_acceptance":
            validate_norm_acceptance_payload(payload)

    def sign(self, actor, payload, now=None, ttl_s=3600):
        require(type(ttl_s) is int and 0 < ttl_s <= 31 * 86400, "invalid evidence TTL")
        row, key = self._principal(actor)
        payload = deepcopy(payload)
        payload.setdefault("project_id", self.config["project_id"])
        payload.setdefault("actor", actor)
        self._payload(payload, actor, row)
        issued = _time(now)
        envelope = {"schema_version": 1, "algorithm": "HMAC-SHA256", "key_id": row["key_id"],
                    "actor": actor, "issued_at": issued.isoformat(),
                    "expires_at": (issued + timedelta(seconds=ttl_s)).isoformat(),
                    "payload_sha256": digest(payload), "payload": payload}
        envelope["signature"] = hmac.new(key, canonical(envelope), hashlib.sha256).hexdigest()
        return envelope

    def verify_receipt(self, envelope, expected_binding=None, now=None):
        require(isinstance(envelope, dict) and set(envelope) == ENVELOPE_FIELDS,
                "invalid signed evidence envelope")
        require(type(envelope["schema_version"]) is int and envelope["schema_version"] == 1 and
                envelope["algorithm"] == "HMAC-SHA256", "unsupported evidence signature")
        row, key = self._principal(envelope["actor"])
        require(envelope["key_id"] == row["key_id"], "revoked or mismatched signing key")
        body = {k: v for k, v in envelope.items() if k != "signature"}
        actual = hmac.new(key, canonical(body), hashlib.sha256).hexdigest()
        require(isinstance(envelope["signature"], str) and HEX256.fullmatch(envelope["signature"]) and
                hmac.compare_digest(actual, envelope["signature"]), "invalid evidence signature")
        payload = envelope["payload"]
        self._payload(payload, envelope["actor"], row)
        require(envelope["payload_sha256"] == digest(payload), "evidence payload digest mismatch")
        current, issued, expires = _time(now), instant(envelope["issued_at"]), instant(envelope["expires_at"])
        require(issued <= current < expires and issued < expires, "expired or future evidence")
        require(expires - issued <= timedelta(days=31), "evidence validity exceeds maximum TTL")
        expected = expected_binding or {}
        require(isinstance(expected, dict), "expected evidence binding must be an object")
        for name, value in expected.items():
            if name not in {"required_role", "implementers"}:
                require(payload.get(name) == value, f"evidence binding mismatch: {name}")
        if "required_role" in expected:
            require(expected["required_role"] in row["roles"], "missing required evidence role")
        implementers = expected.get("implementers", [])
        _names(implementers, "implementers", allow_empty=True)
        if payload["kind"] in REVIEW_KINDS or expected.get("required_role") == "independent_reviewer":
            require(envelope["actor"] not in implementers, "self acceptance is forbidden")
        return {"actor": envelope["actor"], "roles": deepcopy(row["roles"]),
                "payload": deepcopy(payload), "envelope_sha256": digest(envelope),
                "issued_at": issued.isoformat(), "expires_at": expires.isoformat()}

    verify = verify_receipt


def verify_evidence_file(path, expected_sha256):
    require(isinstance(expected_sha256, str) and HEX256.fullmatch(expected_sha256), "invalid artifact digest")
    result = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(65536), b""):
            result.update(block)
    require(hmac.compare_digest(result.hexdigest(), expected_sha256), "evidence artifact digest mismatch")
    return True


def _path(value):
    require(nonblank(value), "empty action path")
    path = PurePosixPath(value)
    require(value == str(path) and not path.is_absolute() and ".." not in path.parts and
            not any(c in value for c in ("\\", "*", "?", "[", ":")), "invalid action path")
    return value


class PolicyEngine:
    """Evaluate a host-selected policy snapshot, never a candidate-selected policy."""

    def __init__(self, policy, authority):
        self.policy = deepcopy(policy)
        self.authority = authority
        require(type(policy.get("schema_version")) is int and policy["schema_version"] == 1 and nonblank(policy.get("project_id")) and
                nonblank(policy.get("snapshot")), "invalid trusted policy")
        require(isinstance(policy.get("grants"), list), "missing trusted grants")
        require(isinstance(policy.get("profiles"), dict) and policy["profiles"], "missing risk profiles")
        for profile in policy["profiles"].values():
            require(isinstance(profile, dict), "invalid risk profile")
            _names(profile.get("allow_deferred", []), "deferred categories", allow_empty=True)
        require(isinstance(policy.get("required_gates"), dict), "required gate stages must be explicit")
        for stage, gates in policy["required_gates"].items():
            require(nonblank(stage), "invalid policy stage")
            _names(gates, "required stage gates", allow_empty=True)
        _names(policy.get("protected_paths", []), "protected paths", allow_empty=True)
        _names(policy.get("nonwaivable", []), "nonwaivable categories", allow_empty=True)
        budget = policy.get("debt_budget", {})
        require(type(budget.get("max_open")) is int and budget["max_open"] >= 0 and
                type(budget.get("max_risk")) is int and budget["max_risk"] >= 0, "invalid debt budget")
        norm_inventory(self.policy)  # optional extension; malformed coverage never silently falls back

        if "l0" in self.policy:
            require(self.authority.config["project_id"] == self.policy["project_id"], "foreign L0 trust store")
            rules(self.policy, self.authority.config["principals"])

    def _binding(self, request):
        return {k: request[k] for k in ("project_id", "target_id", "revision", "snapshot")}

    def _scoped_grants(self, request, paths, records, now, assessment=None):
        # This also runs for delegated signers. Carry the next L0 boundary
        # through the existing grant-expiration path for every caller.
        if "l0" in self.policy:
            require(self.authority.config["project_id"] == self.policy["project_id"], "foreign L0 trust store")
            check = assess_l0(self.policy, self.authority.config["principals"], request, paths, _time(now))
        else:
            check = {"status": "not_configured"}
        if assessment is not None:
            assessment.update(check)
        require(check["status"] != "blocked",
                f"L0 denied {request['action']} for {request['actor']}" +
                (" (unresolved conflict)" if check.get("escalation") else ""))
        grants = []
        for grant in self.policy["grants"]:
            require(isinstance(grant, dict) and nonblank(grant.get("actor")), "invalid scoped grant")
            for key in ("actions", "targets", "stages", "profiles", "paths", "record_ids"):
                if key in grant:
                    _names(grant[key], f"grant {key}", allow_empty=True)
            if grant.get("actor") != request["actor"] or request["action"] not in grant.get("actions", []):
                continue
            if request["target_id"] not in grant.get("targets", []) and "*" not in grant.get("targets", []):
                continue
            if request["stage"] not in grant.get("stages", ["local"]) or request["profile"] not in grant.get("profiles", ["standard"]):
                continue
            if grant.get("expires_at") is not None and instant(grant["expires_at"]) <= _time(now):
                continue
            if not all(any(fnmatch.fnmatchcase(p, pattern) for pattern in grant.get("paths", [])) for p in paths):
                continue
            if not set(records) <= set(grant.get("record_ids", [])) and "*" not in grant.get("record_ids", []):
                continue
            boundary = check.get("valid_until")
            if boundary and (not grant.get("expires_at") or instant(boundary) < instant(grant["expires_at"])):
                grant = {**grant, "expires_at": boundary}
            grants.append(grant)
        return grants

    def _verify_waiver(self, envelope, request, now, match_scope=True, deadlines=None):
        implementers = _names(request.get("implementers"), "waiver implementers")
        verified = self.authority.verify_receipt(envelope, {**self._binding(request), "kind": "waiver",
            "implementers": implementers,
            **({"source_sha256": request["source_sha256"]} if "source_sha256" in request else {})}, now)
        waiver = verified["payload"]
        for key in ("scope", "risk", "reason", "owner", "expires_at", "exit_condition", "evidence_ref",
                    "target_stage", "category", "profile", "record_ids"):
            require(key in waiver, f"incomplete waiver: {key}")
        require(all(nonblank(waiver[k]) for k in ("reason", "owner", "exit_condition", "evidence_ref")),
                "incomplete waiver rationale")
        require(nonblank(waiver["profile"]) and waiver["profile"] in self.policy["profiles"],
                "unknown waiver risk profile")
        require(nonblank(waiver["target_stage"]) and waiver["target_stage"] in self.policy["required_gates"],
                "undeclared waiver stage")
        require(not match_scope or (waiver["profile"] == request["profile"] and
                waiver["target_stage"] == request["stage"]), "waiver risk profile or stage mismatch")
        scope = [_path(p) for p in _names(waiver["scope"], "waiver scope", allow_empty=True)]
        records = _names(waiver["record_ids"], "waiver records", allow_empty=True)
        require(not match_scope or (set(scope) == set(request["paths"]) and
                set(records) == set(request["record_ids"])), "waiver scope mismatch")
        require(waiver["category"] not in self.policy["nonwaivable"], "nonwaivable condition")
        require(waiver["category"] in self.policy["profiles"][waiver["profile"]]["allow_deferred"],
                "risk profile forbids this deferral")
        require(instant(waiver["expires_at"]) > _time(now), "expired waiver")
        require(type(waiver["risk"]) is int and waiver["risk"] >= 0, "invalid waiver risk")
        signer_request = {**request, "actor": verified["actor"], "action": "waive",
                          "profile": waiver["profile"], "stage": waiver["target_stage"]}
        grants = self._scoped_grants(signer_request, scope, records, now)
        require(grants, "waiver signer has no scoped waive grant")
        if deadlines is not None:
            deadlines.extend([waiver["expires_at"], verified["expires_at"]])
            deadlines.extend(g["expires_at"] for g in grants if g.get("expires_at"))
        return waiver

    def evaluate_host_action(self, request, now=None):
        """Adapt the two-argument host callback to approvals bound in its request."""
        approvals = request.get("approvals", ()) if isinstance(request, dict) else ()
        return self.evaluate(request, now=now, approvals=approvals)

    def evaluate(self, request, now=None, waivers=(), active_debt=(), approvals=()):
        """Return a decision with reasons; never relax missing mandatory gates."""
        reasons, accepted_waivers, deadlines, valid_until = [], [], [], None
        norm_assessment = pending_norm_assessment(self.policy)
        l0 = {"status": "not_evaluated" if "l0" in self.policy else "not_configured"}
        try:
            now = _time(now).isoformat()
            require(isinstance(request, dict), "action request must be an object")
            for key in ("actor", "action", "target_id", "revision", "snapshot", "project_id", "profile", "stage"):
                require(nonblank(request.get(key)), f"missing request binding: {key}")
            require(request["snapshot"] == self.policy["snapshot"] and
                    request["project_id"] == self.policy["project_id"], "stale or foreign policy binding")
            require(request["profile"] in self.policy["profiles"], "unknown risk profile")
            require(request["stage"] in self.policy["required_gates"], "undeclared policy stage")
            paths = [_path(p) for p in _names(request.get("paths", []), "action paths", allow_empty=True)]
            records = _names(request.get("record_ids", []), "record IDs", allow_empty=True)
            _names(request.get("implementers", []), "implementers", allow_empty=True)
            require(request["actor"] in self.authority.config["principals"], "unknown action principal")
            principal, _ = self.authority._principal(request["actor"])
            require(principal.get("active", True), "revoked action principal")
            require("*" in principal["targets"] or request["target_id"] in principal["targets"],
                    "principal target out of scope")
            action_roles = {"accept": {"independent_reviewer"}, "review": {"independent_reviewer"},
                "waive": {"governance_owner", "human"}, "change_policy": {"governance_owner", "human"},
                "change_oracle": {"independent_reviewer", "governance_owner"},
                "approve_protected_change": {"governance_owner", "human"},
                "release": {"release_authority"}, "merge": {"release_authority"},
                "deploy": {"release_authority"}, "rollback": {"release_authority"}}
            require(request["action"] not in action_roles or
                    set(principal["roles"]) & action_roles[request["action"]], "action role mismatch")
            grants = self._scoped_grants(request, paths, records, now, l0)
            require(grants, "no scoped action grant")
            deadlines.extend(g["expires_at"] for g in grants if g.get("expires_at"))
            if request["action"] in {"accept", "review", "waive", "change_policy", "change_oracle",
                                      "approve_protected_change"}:
                implementers = _names(request.get("implementers"), "independent action implementers")
                require(request["actor"] not in implementers, "separation of duties conflict")
            protected = any(fnmatch.fnmatchcase(path, pattern) for path in paths
                            for pattern in self.policy.get("protected_paths", []))
            if protected:
                implementers = _names(request.get("implementers"), "protected change implementers")
                approval_request = digest({k: request[k] for k in sorted(request) if k != "approvals"})
                approved = False
                for envelope in approvals:
                    proof = self.authority.verify_receipt(envelope, {**self._binding(request),
                        "kind": "authorization",
                        "implementers": implementers}, now)
                    if set(proof["roles"]) & {"governance_owner", "human"} and proof["payload"].get("request_sha256") == approval_request:
                        require(proof["actor"] != request["actor"], "request actor cannot approve its own protected change")
                        signer_request = {**request, "actor": proof["actor"], "action": "approve_protected_change"}
                        approval_grants = self._scoped_grants(signer_request, paths, records, now)
                        require(approval_grants, "protected approval signer has no scoped approve_protected_change grant")
                        approved = True
                        deadlines.append(proof["expires_at"])
                        deadlines.extend(g["expires_at"] for g in approval_grants if g.get("expires_at"))
                require(approved, "protected change requires an independent bound approval")
            required_gates = self.policy["required_gates"][request["stage"]]
            if required_gates:
                require(isinstance(request.get("source_sha256"), str) and HEX256.fullmatch(request["source_sha256"]),
                        "mandatory gates require an actual candidate source digest")
            gate_results = {}
            for envelope in request.get("gate_receipts", []):
                proof = self.authority.verify_receipt(envelope, {**self._binding(request),
                    "kind": "verification", "stage": request["stage"],
                    **({"source_sha256": request["source_sha256"]} if "source_sha256" in request else {})}, now)
                payload = proof["payload"]
                require(payload["id"] not in gate_results, "duplicate gate receipt")
                gate_results[payload["id"]] = payload.get("observation", {}).get("status")
                deadlines.append(proof["expires_at"])
            norm_assessment, norm_deadlines = assess_norms(
                self.policy, request, self.authority, gate_results, now, self._scoped_grants)
            deadlines.extend(norm_deadlines)
            require(norm_assessment["status"] in {"pass", "not_configured"},
                    "; ".join(norm_assessment["reasons"]))
            require(all(gate_results.get(gate) == "pass" for gate in required_gates), "missing or failed mandatory gate")
            unresolved = _names(request.get("unresolved_conditions", []), "unresolved conditions", allow_empty=True)
            require(not (set(unresolved) & set(self.policy["nonwaivable"])),
                    "unresolved nonwaivable condition")
            # Supplied active debt is itself authenticated and target-bound. The
            # host must supply its complete durable ledger; omitted debt cannot
            # be discovered by a stateless predicate.
            ledger = {}
            for envelope, match_scope in [*((w, False) for w in active_debt), *((w, True) for w in waivers)]:
                waiver = self._verify_waiver(envelope, request, now, match_scope=match_scope, deadlines=deadlines)
                require(waiver["id"] not in ledger, "duplicate waiver ID")
                ledger[waiver["id"]] = waiver
            budget = self.policy["debt_budget"]
            require(len(ledger) <= budget["max_open"] and
                    sum(w["risk"] for w in ledger.values()) <= budget["max_risk"], "cumulative debt budget exceeded")
            accepted_waivers = [self._verify_waiver(w, request, now)["id"] for w in waivers]
            if deadlines:
                valid_until = min(instant(value) for value in deadlines).isoformat()
        except (ValueError, KeyError, TypeError) as exc:
            reasons.append(str(exc))
        return {"allowed": not reasons, "reasons": reasons, "snapshot": self.policy["snapshot"],
                "accepted_waiver_ids": accepted_waivers if not reasons else [],
                "valid_until": valid_until if not reasons else None,
                "norm_assessment": norm_assessment, "l0_assessment": l0,
                "waiver_is_test_pass": False, "program_completion_authorized": False}
