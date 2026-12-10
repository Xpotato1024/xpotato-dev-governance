"""Versioned production input normalization; observations never grant authority.

Times are integer epoch seconds and intervals are half open.  Extension fields
are retained and hashed, so a caller cannot mutate unexamined policy inputs
without invalidating a plan.  Evidence references are bindings, not signatures.
"""
from copy import deepcopy
import hashlib
import json
import math
import re


EVENTS = frozenset({"artifact_ready", "check_pass", "independent_acceptance"})
PHASES = frozenset({"research", "implement", "verify", "review", "integrate", "audit", "release", "investigate", "rework"})
IMPLEMENTER_PHASES = frozenset({"implement", "investigate", "rework", "integrate"})
INDEPENDENT_PHASES = frozenset({"review", "audit", "release"})
STATES = frozenset({"pending", "running", "done", "blocked", "uncertain_execution"})
_SHA = re.compile(r"^[0-9a-f]{64}$")


def canonical_json(value):
    """Stable UTF-8 JSON, rejecting nonfinite numbers and non-JSON values."""
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                          allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("production data must contain finite JSON values") from exc


def _need(condition, message):
    if not condition:
        raise ValueError(message)


def _object(value, path):
    _need(isinstance(value, dict) and all(isinstance(key, str) for key in value), path + " must be an object with string keys")
    return value


def _text(value, path):
    _need(isinstance(value, str) and bool(value.strip()), path + " must be nonblank text")
    return value


def _int(value, path, minimum=None):
    _need(type(value) is int and abs(value) <= 2 ** 53, path + " must be an integer within exact JSON range")
    if minimum is not None:
        _need(value >= minimum, path + " must be >= " + str(minimum))
    return value


def _nullable_int(value, path):
    if value is not None:
        _int(value, path)
    return value


def _boolean(value, path):
    _need(type(value) is bool, path + " must be a boolean")
    return value


def _list(value, path):
    _need(isinstance(value, list), path + " must be an array")
    return value


def _ids(value, path, nonempty=False):
    _list(value, path)
    for item in value:
        _text(item, path + "[]")
    _need(len(set(value)) == len(value), path + " contains duplicate IDs")
    _need(not nonempty or bool(value), path + " must not be empty")
    return value


def _sha(value, path):
    _need(isinstance(value, str) and _SHA.fullmatch(value) is not None, path + " must be a lowercase SHA-256 digest")
    return value


def _records(value, path):
    _list(value, path)
    found = set()
    for index, row in enumerate(value):
        _object(row, path + "[" + str(index) + "]")
        identifier = _text(row.get("id"), path + ".id")
        _need(identifier not in found, path + " contains duplicate ID: " + identifier)
        found.add(identifier)
    return value


def _validate_artifact_lineage(event, event_name):
    carry_keys = {"carried_to_source_sha256", "carried_scope_version", "source_transition_ref", "source_transitions"}
    if not (carry_keys & event.keys()):
        return
    _need(event_name == "artifact_ready", "only artifact readiness may carry historical source lineage")
    _need(carry_keys <= event.keys(), "artifact lineage must include complete source transition bindings")
    _sha(event["carried_to_source_sha256"], "artifact.carried_to_source_sha256")
    scope = _text(event["carried_scope_version"], "artifact.carried_scope_version")
    _text(event["source_transition_ref"], "artifact.source_transition_ref")
    chain = _list(event["source_transitions"], "artifact.source_transitions")
    _need(bool(chain), "artifact source lineage must not be empty")
    previous, observed = event["source_sha256"], event["observed_at"]
    attempts = set()
    for link in chain:
        _object(link, "source transition")
        _sha(link.get("from_source_sha256"), "source_transition.from_source_sha256")
        _sha(link.get("source_sha256"), "source_transition.source_sha256")
        _text(link.get("attempt_id"), "source_transition.attempt_id")
        _text(link.get("evidence_ref"), "source_transition.evidence_ref")
        _int(link.get("observed_at"), "source_transition.observed_at")
        _need(link["from_source_sha256"] == previous, "artifact source lineage is not contiguous")
        _need(link.get("scope_version") == scope, "artifact source lineage changes authorized scope")
        _need(link["observed_at"] >= observed, "artifact source lineage moves backwards in time")
        _need(link["attempt_id"] not in attempts, "artifact source lineage repeats an execution attempt")
        attempts.add(link["attempt_id"])
        previous, observed = link["source_sha256"], link["observed_at"]
    _need(previous == event["carried_to_source_sha256"], "artifact source lineage does not reach carried source")
    _need(event["source_transition_ref"] == chain[-1]["attempt_id"], "artifact source transition reference does not bind final attempt")


def validate_problem(problem):
    """Return an isolated normalized snapshot, or raise ``ValueError``.

    Unresolved scope is valid only when explicitly represented by a planning
    package.  Stale/missing event evidence remains representable: the planner
    must retain it as unresolved work instead of silently calling it complete.
    """
    _object(problem, "problem")
    canonical_json(problem)
    p = deepcopy(problem)
    _need(type(p.get("schema_version")) is int and p["schema_version"] == 1, "schema_version must be 1")
    for key in ("id", "revision", "policy_snapshot"):
        _text(p.get(key), key)
    now = _int(p.get("now"), "now")
    horizon = _int(p.get("horizon_end"), "horizon_end")
    _need(horizon > now, "horizon_end must be later than now")
    policy = _object(p.get("policy"), "policy")
    _int(policy.get("wip_limit"), "policy.wip_limit", 1)
    _int(policy.get("freeze_until"), "policy.freeze_until", now)
    _int(policy.get("dispatch_grace_s"), "policy.dispatch_grace_s", 1)
    for key in ("orders", "resources", "operations", "planning_packages", "reservations"):
        p.setdefault(key, [])
        _list(p[key], key)
    orders = {}
    for order in _records(p["orders"], "orders"):
        oid = order["id"]
        for key in ("target_id", "revision", "scope_version"):
            _text(order.get(key), "order " + oid + "." + key)
        _sha(order.get("source_sha256"), "order " + oid + ".source_sha256")
        _ids(order.get("required_ids"), "order " + oid + ".required_ids", True)
        _int(order.get("priority", 0), "order " + oid + ".priority", 0)
        order.setdefault("priority", 0)
        _int(order.get("created_at", now), "order " + oid + ".created_at")
        order.setdefault("created_at", now)
        for key in ("due_at", "released_at", "accepted_at"):
            order.setdefault(key, None)
            _nullable_int(order[key], "order " + oid + "." + key)
        if order["accepted_at"] is not None:
            _need(order["released_at"] is not None and order["accepted_at"] >= order["released_at"], "accepted order needs its release time")
            _need(order["accepted_at"] <= now, "accepted_at cannot be in the future")
        order.setdefault("implementers", [])
        _ids(order["implementers"], "order " + oid + ".implementers")
        orders[oid] = order
    resources = {}
    for resource in _records(p["resources"], "resources"):
        rid = resource["id"]
        _need(resource.get("kind") in {"renewable", "consumable", "quota"}, "invalid resource kind: " + rid)
        _int(resource.get("capacity"), "resource " + rid + ".capacity", 0)
        resource.setdefault("calendar", [])
        _list(resource["calendar"], "resource " + rid + ".calendar")
        for span in resource["calendar"]:
            _object(span, "calendar span")
            _int(span.get("start"), "calendar.start")
            _int(span.get("end"), "calendar.end")
            _int(span.get("capacity"), "calendar.capacity", 0)
            _need(span["end"] > span["start"], "calendar interval must be nonempty")
        resource["calendar"].sort(key=lambda span: (span["start"], span["end"]))
        _need(all(a["end"] <= b["start"] for a, b in zip(resource["calendar"], resource["calendar"][1:])), "calendar overrides overlap: " + rid)
        _need(resource["kind"] != "consumable" or not resource["calendar"], "consumable budgets cannot have a capacity calendar")
        resource.setdefault("consumed", 0)
        _int(resource["consumed"], "resource " + rid + ".consumed", 0)
        resource.setdefault("charges", [])
        _list(resource["charges"], "resource " + rid + ".charges")
        for charge in resource["charges"]:
            _object(charge, "quota charge")
            _int(charge.get("at"), "charge.at")
            _int(charge.get("amount"), "charge.amount", 1)
            _need(charge["at"] <= now, "historical quota charge cannot be in the future")
        resource["charges"].sort(key=lambda charge: (charge["at"], charge["amount"]))
        _need(resource["kind"] == "consumable" or resource["consumed"] == 0, "consumed is only valid on consumable resources")
        _need(resource["kind"] == "quota" or not resource["charges"], "charges are only valid on quota resources")
        if resource["kind"] == "quota":
            _int(resource.get("window_s"), "quota " + rid + ".window_s", 1)
        resources[rid] = resource
    operations = {}
    coverage = {oid: set() for oid in orders}
    for op in _records(p["operations"], "operations"):
        identifier = op["id"]
        _need(op.get("order_id") in orders, "unknown owning order: " + identifier)
        order = orders[op["order_id"]]
        _ids(op.get("requirement_ids"), "operation " + identifier + ".requirement_ids", True)
        _need(set(op["requirement_ids"]) <= set(order["required_ids"]), "operation is outside authorized requirements: " + identifier)
        coverage[order["id"]].update(op["requirement_ids"])
        _need(op.get("phase") in PHASES, "invalid operation phase: " + identifier)
        op.setdefault("state", "pending")
        _need(op["state"] in STATES, "invalid operation state: " + identifier)
        op.setdefault("not_before", now)
        _int(op["not_before"], "operation.not_before")
        _text(op.get("task_family"), "operation " + identifier + ".task_family")
        op.setdefault("depends_on", [])
        _list(op["depends_on"], "operation.depends_on")
        seen_edges = set()
        for edge in op["depends_on"]:
            _object(edge, "dependency")
            _text(edge.get("operation_id"), "dependency.operation_id")
            _need(edge.get("event") in EVENTS, "dependency event must be typed")
            edge_key = (edge["operation_id"], edge["event"])
            _need(edge_key not in seen_edges, "duplicate dependency edge: " + identifier)
            seen_edges.add(edge_key)
            if "source_sha256" in edge:
                _sha(edge["source_sha256"], "dependency.source_sha256")
        _ids(op.get("produces"), "operation " + identifier + ".produces", True)
        _need(set(op["produces"]) <= EVENTS, "invalid produced event: " + identifier)
        if "independent_acceptance" in op["produces"]:
            _need(op["phase"] in INDEPENDENT_PHASES, "independent acceptance must come from review/audit/release")
        op.setdefault("events", {})
        _object(op["events"], "operation.events")
        _need(set(op["events"]) <= set(op["produces"]), "recorded event not produced by operation: " + identifier)
        for event_name, event in op["events"].items():
            _object(event, "event " + event_name)
            _sha(event.get("source_sha256"), "event.source_sha256")
            _text(event.get("evidence_ref"), "event.evidence_ref")
            _int(event.get("observed_at"), "event.observed_at")
            if event.get("expires_at") is not None:
                _int(event["expires_at"], "event.expires_at")
                _need(event["expires_at"] > event["observed_at"], "event expiry must follow observation")
            _validate_artifact_lineage(event, event_name)
        op.setdefault("modes", [])
        for mode in _records(op["modes"], "operation " + identifier + ".modes"):
            for key in ("actor", "profile_id", "estimate_key"):
                _text(mode.get(key), "mode." + key)
            _need(mode.get("kind") in {"machine", "model"}, "mode.kind must be machine or model")
            mode.setdefault("duration_s", None)
            if mode["duration_s"] is not None:
                _int(mode["duration_s"], "mode.duration_s", 1)
            mode.setdefault("setup_s", 0)
            _int(mode["setup_s"], "mode.setup_s", 0)
            _object(mode.get("demands"), "mode.demands")
            for rid, demand in mode["demands"].items():
                _need(rid in resources, "mode names unknown resource: " + rid)
                _int(demand, "resource demand", 1)
            mode.setdefault("cost", 0)
            _need(type(mode["cost"]) in (int, float) and math.isfinite(mode["cost"]) and mode["cost"] >= 0, "mode.cost must be finite and nonnegative")
            mode.setdefault("eligible", False)
            _boolean(mode["eligible"], "mode.eligible")
            mode.setdefault("valid_until", None)
            _nullable_int(mode["valid_until"], "mode.valid_until")
            mode.setdefault("qualification_ref", None)
            if mode["qualification_ref"] is not None:
                _text(mode["qualification_ref"], "mode.qualification_ref")
            mode.setdefault("writes", False)
            _boolean(mode["writes"], "mode.writes")
            mode.setdefault("workspace_resource", None)
            if mode["workspace_resource"] is not None:
                _text(mode["workspace_resource"], "mode.workspace_resource")
            if mode["writes"]:
                workspace = resources.get(mode["workspace_resource"])
                _need(workspace is not None and workspace["kind"] == "renewable" and workspace["capacity"] == 1
                      and all(span["capacity"] <= 1 for span in workspace["calendar"])
                      and mode["demands"].get(mode["workspace_resource"]) == 1,
                      "writes require an exclusive renewable workspace resource at demand one")
        operations[identifier] = op
    policy.setdefault("commitments", [])
    _list(policy["commitments"], "policy.commitments")
    committed_orders = set()
    for commitment in policy["commitments"]:
        _object(commitment, "policy commitment")
        _need(commitment.get("order_id") in orders and commitment["order_id"] not in committed_orders, "commitment order unknown or duplicate")
        committed_orders.add(commitment["order_id"])
        _int(commitment.get("due_at"), "commitment.due_at")
        _text(commitment.get("authorization_ref"), "commitment.authorization_ref")
    if "replay" in policy:
        replay = _object(policy["replay"], "policy.replay")
        replay.setdefault("order", [])
        replay.setdefault("modes", {})
        _ids(replay["order"], "policy.replay.order")
        _need(set(replay["order"]) <= set(operations), "replay names unknown operation")
        _object(replay["modes"], "policy.replay.modes")
        for oid, mode_id in replay["modes"].items():
            _need(oid in operations and mode_id in {mode["id"] for mode in operations[oid]["modes"]}, "replay selects unknown operation/mode")
    for op in operations.values():
        for edge in op["depends_on"]:
            producer = operations.get(edge["operation_id"])
            _need(producer is not None, "dependency names unknown operation: " + edge["operation_id"])
            _need(edge["event"] in producer["produces"], "dependency asks for an event its producer cannot emit: " + op["id"])
    # Kahn's algorithm avoids recursion limits on large ledgers.
    degrees = {oid: 0 for oid in operations}
    successors = {oid: [] for oid in operations}
    for op in operations.values():
        for predecessor in {edge["operation_id"] for edge in op["depends_on"]}:
            degrees[op["id"]] += 1
            successors[predecessor].append(op["id"])
    ready = [oid for oid, degree in degrees.items() if degree == 0]
    count = 0
    while ready:
        oid = ready.pop()
        count += 1
        for successor in successors[oid]:
            degrees[successor] -= 1
            if degrees[successor] == 0:
                ready.append(successor)
    _need(count == len(operations), "expanded typed event dependency graph contains a cycle")
    for package in _records(p["planning_packages"], "planning_packages"):
        _need(package.get("order_id") in orders, "planning package names unknown order")
        _ids(package.get("requirement_ids"), "planning_package.requirement_ids", True)
        order = orders[package["order_id"]]
        _need(set(package["requirement_ids"]) <= set(order["required_ids"]), "planning package is outside authorized scope")
        coverage[order["id"]].update(package["requirement_ids"])
        for key in ("owner", "description"):
            _text(package.get(key), "planning_package." + key)
        _int(package.get("next_review_at"), "planning_package.next_review_at")
        _int(package.get("budget_s"), "planning_package.budget_s", 1)
    for oid, order in orders.items():
        missing = set(order["required_ids"]) - coverage[oid]
        _need(not missing, "uncovered required obligations for " + oid + ": " + ", ".join(sorted(missing)) + "; add operations or an unresolved planning package")
    reserved = set()
    for row in p["reservations"]:
        _object(row, "reservation")
        oid = row.get("operation_id")
        _need(oid in operations and oid not in reserved, "reservation operation missing or duplicated")
        reserved.add(oid)
        _need(row.get("mode_id") in {mode["id"] for mode in operations[oid]["modes"]}, "reservation mode is unknown")
        _int(row.get("start"), "reservation.start")
        _int(row.get("end"), "reservation.end")
        _need(row["end"] > row["start"], "reservation interval must be nonempty")
        _need(row.get("state") in {"reserved", "running", "uncertain_execution"}, "invalid reservation state")
        row.setdefault("frozen", False)
        _boolean(row["frozen"], "reservation.frozen")
        _need(operations[oid]["state"] != "done", "completed operations cannot retain a reservation")
    p["orders"].sort(key=lambda row: row["id"])
    p["resources"].sort(key=lambda row: row["id"])
    p["operations"].sort(key=lambda row: row["id"])
    p["planning_packages"].sort(key=lambda row: row["id"])
    p["reservations"].sort(key=lambda row: row["operation_id"])
    return p


def problem_digest(problem):
    return hashlib.sha256(canonical_json(validate_problem(problem))).hexdigest()


def event_is_current(problem, operation, event, *, at=None):
    """Check source/lineage and clock; only the host authenticates observations.

    Historical artifact readiness can survive an authenticated sequential edit
    through an explicit contiguous host-observed lineage. Check and acceptance
    evidence always require the exact current full source, without this exception.
    """
    when = problem["now"] if at is None else at
    order = next((row for row in problem["orders"] if row["id"] == operation["order_id"]), None)
    observation = operation.get("events", {}).get(event)
    if not order or not isinstance(observation, dict):
        return False
    bound = observation.get("source_sha256") == order["source_sha256"]
    if not bound and event == "artifact_ready":
        try:
            _validate_artifact_lineage(observation, event)
        except (ValueError, KeyError, TypeError):
            return False
        chain = observation.get("source_transitions", [])
        bound = bool(chain and observation.get("carried_to_source_sha256") == order["source_sha256"]
                     and observation.get("carried_scope_version") == order["scope_version"]
                     and chain[-1]["observed_at"] <= when)
    return bool(bound and isinstance(observation.get("evidence_ref"), str) and observation["evidence_ref"].strip()
                and type(observation.get("observed_at")) is int and observation["observed_at"] <= when
                and (observation.get("expires_at") is None or type(observation["expires_at"]) is int and when < observation["expires_at"]))


def operation_is_complete(problem, operation):
    return operation["state"] == "done" and all(event_is_current(problem, operation, event) for event in operation["produces"])


def fixed_reservations(problem):
    """Copy immutable holds; ambiguous execution never releases capacity by time."""
    states = {op["id"]: op["state"] for op in problem["operations"]}
    result = []
    for raw in problem.get("reservations", []):
        live = raw["state"] in {"running", "uncertain_execution"} or states[raw["operation_id"]] in {"running", "uncertain_execution"}
        if live or raw["frozen"] or raw["start"] < problem["policy"]["freeze_until"]:
            row = deepcopy(raw)
            if row["state"] == "uncertain_execution" or states[row["operation_id"]] == "uncertain_execution":
                row["end"] = max(row["end"], problem["horizon_end"])
            result.append(row)
    return result


def capacity_at(resource, when):
    for span in resource["calendar"]:
        if span["start"] <= when < span["end"]:
            return span["capacity"]
    return resource["capacity"]
