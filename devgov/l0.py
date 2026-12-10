"""Finite host-adopted L0 rules. Only the grant evaluator can authorize actions."""
from dataclasses import dataclass
from datetime import datetime
from pathlib import PurePosixPath
import re
import unicodedata

from .core import digest, require
from .continuity import instant

_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")
_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z\Z")
_SCOPE = ("actor", "target", "action", "stage", "profile")
_FIELDS = {"id", "effect", "from", "until", *_SCOPE}
_ACTIONS = {"implement", "execute", "accept", "review", "waive", "change_policy",
            "change_oracle", "approve_protected_change", "release", "merge", "deploy", "rollback"}


def resolve_effects(permit, deny):
    return permit is True and deny is False


def resolve_paths(effects):
    seen = False
    for permit, deny in effects:
        if not resolve_effects(permit, deny):
            return False
        seen = True
    return seen


def overlap_start(left_start, left_end, right_start, right_end):
    start = max(left_start, right_start)
    return start if start < min(left_end, right_end) else None


def _name(value):
    require(isinstance(value, str) and _NAME.fullmatch(value), "invalid L0 identifier")
    return value


def _timestamp(value):
    require(isinstance(value, str) and _TIME.fullmatch(value), "L0 requires a UTC timestamp ending in Z")
    return instant(value)


def _path(value, prefix=False):
    require(isinstance(value, str) and value and value == str(PurePosixPath(value))
            and not value.startswith("/") and (prefix or value != ".")
            and ".." not in PurePosixPath(value).parts
            and not any(c in value for c in "\\*?[:")
            and unicodedata.is_normalized("NFC", value)
            and not any(unicodedata.category(c) in {"Cc", "Cs", "Cf"} for c in value), "invalid L0 path")
    return value


@dataclass(frozen=True)
class Rule:
    id: str
    effect: str
    scope: tuple
    path: str
    prefix: bool
    start: datetime
    end: datetime
    restricts: tuple
    exceptions: tuple

    def covers(self, path):
        return path == self.path or self.prefix and (self.path == "." or path.startswith(self.path + "/"))

    def contains(self, other):
        return (self.scope == other.scope and (self.prefix or not other.prefix)
                and self.covers(other.path) and self.start <= other.start and other.end <= self.end)

    def overlaps(self, other):
        if self.scope != other.scope:
            return None
        start = overlap_start(self.start, self.end, other.start, other.end)
        if start is None:
            return None
        for path in (self.path, other.path):
            if self.covers(path) and other.covers(path):
                witness = {**dict(zip(_SCOPE, self.scope)), "path": path if path != "." else "example",
                           "at": start.isoformat(), "until": min(self.end, other.end).isoformat()}
                if path == ".":
                    # A root-root overlap covers every concrete path. Retain the
                    # synthetic concrete witness for clients that evaluate it.
                    witness["path_prefix"] = "."
                return witness
        return None


def _links(row, key):
    values = row.get(key, [])
    require(isinstance(values, list), f"invalid L0 {key}")
    ids = tuple(_name(v) for v in values)
    require(len(ids) == len(set(ids)), f"duplicate L0 {key} link")
    return ids


def _parse(row, policy):
    require(isinstance(row, dict) and row.get("effect") in ("permit", "deny"), "invalid L0 rule effect")
    prefix = "prefix" in row
    field = "prefix" if prefix else "path"
    required = _FIELDS | {field}
    optional = {"restricts", "except_permits"} if row["effect"] == "deny" else set()
    require(required <= set(row) <= required | optional, "invalid or unknown L0 rule fields")
    scope = tuple(_name(row[k]) for k in _SCOPE)
    require(row["action"] in _ACTIONS and row["stage"] in policy["required_gates"]
            and row["profile"] in policy["profiles"], "unknown L0 action, stage or profile")
    start, end = _timestamp(row["from"]), _timestamp(row["until"])
    require(start < end, "empty or reversed L0 time interval")
    return Rule(_name(row["id"]), row["effect"], scope, _path(row[field], prefix), prefix, start, end,
                _links(row, "restricts"), _links(row, "except_permits"))


def rules(policy, principals=None):
    if "l0" not in policy:
        return ()
    require(isinstance(policy.get("required_gates"), dict) and isinstance(policy.get("profiles"), dict),
            "invalid L0 stages or profiles")
    cfg = policy["l0"]
    require(isinstance(cfg, dict) and set(cfg) == {"schema_version", "authority", "rules"}
            and type(cfg["schema_version"]) is int and cfg["schema_version"] == 1, "invalid L0 policy")
    issuer = _name(cfg["authority"])
    require(isinstance(cfg["rules"], list) and cfg["rules"], "empty L0 rules")
    parsed = sorted((_parse(row, policy) for row in cfg["rules"]), key=lambda r: r.id)
    by_id = {r.id: r for r in parsed}
    require(len(parsed) == len(by_id), "duplicate L0 rule ID")
    if principals is not None:
        require(issuer in principals and set(principals[issuer]["roles"]) & {"human", "governance_owner"}
                and principals[issuer].get("active", True), "unknown or inactive L0 authority")
        for r in parsed:
            require(r.scope[0] in principals, "unknown L0 actor")
            targets = principals[issuer]["targets"]
            require("*" in targets or r.scope[1] in targets, "L0 authority outside target scope")
    for r in parsed:
        for ref in r.restricts + r.exceptions:
            other = by_id.get(ref)
            require(other and other.effect == "permit", f"{r.id}: unknown L0 permit link")
            if ref in r.restricts:
                require(other.contains(r) and ref not in r.exceptions, f"{r.id}: invalid L0 restriction")
            else:
                require(r.contains(other) and not other.contains(r),
                        f"{r.id}: L0 exception must be strictly narrower")
    return tuple(parsed)


def _relation(deny, permit):
    if permit.id in deny.restricts:
        return "restriction"
    if permit.id in deny.exceptions:
        return "exception"
    return "conflict"


def analyze_l0(policy, principals=None):
    """Report witnesses over the entire declared time range without granting permission."""
    parsed = rules(policy, principals)
    report = {"status": "pass" if parsed else "not_configured", "rule_count": len(parsed),
              "conflicts": [], "restrictions": [], "exceptions": [],
              "permission_granted": False, "program_completion_authorized": False}
    for deny in (r for r in parsed if r.effect == "deny"):
        for permit in (r for r in parsed if r.effect == "permit"):
            witness = deny.overlaps(permit)
            if witness:
                report[_relation(deny, permit) + "s"].append({
                    "deny": deny.id, "permit": permit.id, "witness": witness})
    if report["conflicts"]:
        report.update(status="blocked", escalation="L0")
    return report


def assess_l0(policy, principals, request, paths, now):
    """Evaluate current concrete paths and bound the next mandatory recheck."""
    parsed = rules(policy, principals)
    if not parsed:
        return {"status": "not_configured"}
    scope = (request["actor"], request["target_id"], request["action"], request["stage"], request["profile"])
    relevant = [r for r in parsed if r.scope == scope]
    effects, rows, deadlines = [], [], []
    conflict = False
    for path in sorted(paths):
        _path(path)
        matching = [r for r in relevant if r.covers(path) and now < r.end]
        deadlines.extend(t for r in matching for t in (r.start, r.end) if t > now)
        active = [r for r in matching if r.start <= now]
        permits = [r for r in active if r.effect == "permit"]
        denials, exceptions, conflicts = [], [], []
        for deny in (r for r in active if r.effect == "deny"):
            unresolved = [p.id for p in permits if _relation(deny, p) == "conflict"]
            conflicts.extend({"permit": p, "deny": deny.id} for p in unresolved)
            if not unresolved and any(p.id in deny.exceptions for p in permits):
                exceptions.append(deny.id)
            else:
                denials.append(deny.id)
        conflict |= bool(conflicts)
        effects.append((bool(permits), bool(denials)))
        rows.append({"path": path, "permits": [r.id for r in permits], "denials": denials,
                     "excepted_denials": exceptions, "conflicts": conflicts})
    result = {"status": "pass" if resolve_paths(effects) else "blocked",
              "authority": policy["l0"]["authority"], "rules_sha256": digest(policy["l0"]),
              "paths": rows, "escalation": "L0" if conflict else None,
              "valid_until": min(deadlines).isoformat() if deadlines else None}
    # Hosts may group identical outstanding notices, never cache decisions.
    if conflict and all(request.get(k) for k in ("project_id", "snapshot", "revision")):
        result["notification_key"] = digest([policy, {**request, "paths": sorted(paths)}, result])
    return result
