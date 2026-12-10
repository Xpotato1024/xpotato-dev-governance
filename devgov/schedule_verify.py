"""Independent deterministic checker for a production plan.

This module does not import the planner or reuse its placement algorithm.  It
checks interval events, rolling-window charges, typed dependencies, WIP and
identity/source bindings directly.  A valid result is evidence of model
consistency, never execution or product-completion authority.
"""
from .production_schema import (
    IMPLEMENTER_PHASES, INDEPENDENT_PHASES, capacity_at, event_is_current,
    fixed_reservations, operation_is_complete, problem_digest, validate_problem,
)


def verify_schedule(problem, plan):
    errors = []
    try:
        p = validate_problem(problem)
    except (ValueError, TypeError, KeyError) as exc:
        return _result(["invalid problem: " + str(exc)], False, None)
    if not isinstance(plan, dict):
        return _result(["plan must be an object"], False, None)
    for key in ("id", "method", "solver_status"):
        if not isinstance(plan.get(key), str) or not plan[key].strip():
            errors.append("plan " + key + " must be nonblank text")
    if plan.get("solver_status") not in {"FEASIBLE", "OPTIMAL", "UNKNOWN", "INFEASIBLE", "MODEL_INVALID"}:
        errors.append("unrecognized solver status")
    if plan.get("solver_status") == "OPTIMAL" and plan.get("method") != "cp-sat":
        errors.append("heuristic cannot claim solver optimality")
    for key in ("permission_granted", "program_completion_authorized"):
        if plan.get(key) is not False:
            errors.append(key + " must be false")
    bindings = {"schema_version": 1, "problem_id": p["id"], "input_digest": problem_digest(p),
                "revision": p["revision"], "policy_snapshot": p["policy_snapshot"], "generated_at": p["now"]}
    for key, expected in bindings.items():
        if plan.get(key) != expected:
            errors.append("stale or invalid plan binding: " + key)
    if plan.get("status") not in {"feasible", "partial", "unknown", "infeasible"}:
        errors.append("invalid plan status")
    if plan.get("status") == "infeasible" and plan.get("solver_status") != "INFEASIBLE":
        errors.append("infeasibility requires a solver proof, not greedy failure")
    orders = {row["id"]: row for row in p["orders"]}
    operations = {row["id"]: row for row in p["operations"]}
    resources = {row["id"]: row for row in p["resources"]}
    modes = {(op["id"], mode["id"]): mode for op in p["operations"] for mode in op["modes"]}
    fixed = {row["operation_id"]: row for row in fixed_reservations(p)}
    complete = {oid for oid, op in operations.items() if operation_is_complete(p, op)}
    uncertain = {op["id"] for op in p["operations"] if op["state"] == "uncertain_execution"}
    uncertain.update(row["operation_id"] for row in p["reservations"] if row["state"] == "uncertain_execution")
    chosen = {}
    if not isinstance(plan.get("reservations"), list):
        errors.append("reservations must be an array")
    for row in plan.get("reservations", []) if isinstance(plan.get("reservations"), list) else []:
        if not isinstance(row, dict):
            errors.append("reservation must be an object")
            continue
        oid = row.get("operation_id")
        if not isinstance(oid, str) or oid not in operations or oid in chosen:
            errors.append("reservation operation unknown or duplicate")
            continue
        mode_id = row.get("mode_id")
        if not isinstance(mode_id, str) or (oid, mode_id) not in modes:
            errors.append("unknown mode for " + oid)
            continue
        if type(row.get("start")) is not int or type(row.get("end")) is not int or row["end"] <= row["start"]:
            errors.append("invalid reservation interval: " + oid)
            continue
        chosen[oid] = row
        op, mode = operations[oid], modes[oid, mode_id]
        hold = fixed.get(oid)
        live = bool(hold and (hold["state"] in {"running", "uncertain_execution"} or op["state"] in {"running", "uncertain_execution"}))
        if row.get("actor") != mode["actor"]:
            errors.append("mode actor mismatch: " + oid)
        if oid in complete:
            errors.append("completed operation scheduled again: " + oid)
        if op["state"] in {"blocked", "done"}:
            errors.append("blocked or stale-completed operation cannot execute without reopening: " + oid)
        if not live and (not mode["eligible"] or (mode["kind"] == "model" and not mode["qualification_ref"])):
            errors.append("unqualified or ineligible mode: " + oid)
        if not live and mode["valid_until"] is not None and mode["valid_until"] < row["end"]:
            errors.append("qualification expires before reservation end: " + oid)
        if not live and (mode["duration_s"] is None or row["end"] - row["start"] != mode["duration_s"] + mode["setup_s"]):
            errors.append("modeled duration/setup mismatch: " + oid)
        if hold is None and row["start"] < p["now"]:
            errors.append("new reservation starts before snapshot time: " + oid)
        if row["start"] < op["not_before"]:
            errors.append("reservation precedes not_before: " + oid)
        if row["end"] > p["horizon_end"] and oid not in uncertain:
            errors.append("reservation exceeds planning horizon: " + oid)
    for oid, hold in fixed.items():
        row = chosen.get(oid)
        if row is None or any(row[key] != hold[key] for key in ("mode_id", "start", "end")):
            errors.append("fixed reservation moved or omitted: " + oid)
    for op in p["operations"]:
        if op["state"] in {"running", "uncertain_execution"} and op["id"] not in fixed:
            errors.append("active execution lacks a capacity hold: " + op["id"])
    unscheduled = {}
    if not isinstance(plan.get("unscheduled"), list):
        errors.append("unscheduled must be an array")
    for row in plan.get("unscheduled", []) if isinstance(plan.get("unscheduled"), list) else []:
        if not isinstance(row, dict):
            errors.append("unscheduled record must be an object")
            continue
        oid = row.get("operation_id")
        if not isinstance(oid, str) or oid not in operations or oid in unscheduled or oid in chosen or oid in complete:
            errors.append("invalid or overlapping unscheduled disposition")
            continue
        if not isinstance(row.get("reason"), str) or not row["reason"].strip():
            errors.append("unscheduled work needs a specific reason: " + oid)
        if type(row.get("next_wakeup_at")) is not int or row["next_wakeup_at"] <= p["now"]:
            errors.append("unscheduled work needs a future reevaluation: " + oid)
        unscheduled[oid] = row
    for oid in operations.keys() - complete - chosen.keys() - unscheduled.keys():
        errors.append("operation has no disposition: " + oid)
    scope_complete = not p["planning_packages"]
    if type(plan.get("scope_complete")) is not bool or plan["scope_complete"] != scope_complete:
        errors.append("scope_complete must reflect unresolved planning packages")
    if plan.get("status") == "feasible" and (unscheduled or not scope_complete or uncertain):
        errors.append("feasible plan omits unresolved work, scope or execution")
    # Identity independence is target-wide and includes future chosen work.
    implementers = {}
    for order in orders.values():
        implementers.setdefault(order["target_id"], set()).update(order["implementers"])
    for oid, row in chosen.items():
        op = operations[oid]
        if op["phase"] in IMPLEMENTER_PHASES:
            implementers[orders[op["order_id"]]["target_id"]].add(modes[oid, row["mode_id"]]["actor"])
    for oid, row in chosen.items():
        op = operations[oid]
        target_implementers = implementers[orders[op["order_id"]]["target_id"]]
        if op["phase"] in INDEPENDENT_PHASES and not target_implementers:
            errors.append("independent review has an unknown implementer set: " + oid)
        if op["phase"] in INDEPENDENT_PHASES and row["actor"] in target_implementers:
            errors.append("review actor is a current or future target implementer: " + oid)
        for edge in op["depends_on"]:
            producer = operations[edge["operation_id"]]
            source = (producer["events"][edge["event"]]["source_sha256"]
                      if producer["id"] not in chosen and event_is_current(p, producer, edge["event"])
                      else orders[producer["order_id"]]["source_sha256"])
            if edge.get("source_sha256", source) != source:
                errors.append("dependency source binding is stale: " + oid)
                continue
            if producer["id"] in chosen:
                if producer["id"] in uncertain:
                    errors.append("dependency producer has uncertain execution: " + oid)
                elif chosen[producer["id"]]["end"] > row["start"]:
                    errors.append("typed dependency precedence violated: " + oid)
            elif event_is_current(p, producer, edge["event"], at=row["start"]):
                if producer["events"][edge["event"]]["observed_at"] > row["start"]:
                    errors.append("dependency evidence postdates start: " + oid)
            elif producer["id"] not in chosen or producer["id"] in uncertain:
                errors.append("dependency has no current event or certain producing reservation: " + oid)
            elif chosen[producer["id"]]["end"] > row["start"]:
                errors.append("typed dependency precedence violated: " + oid)
    # Acceptance covers the current full source. Later writes on the same
    # target cannot be hidden by an unrelated order or an isolated workspace.
    writers = [(oid, row) for oid, row in chosen.items() if modes[oid, row["mode_id"]]["writes"]]
    for oid, row in chosen.items():
        op = operations[oid]
        if op["phase"] in INDEPENDENT_PHASES:
            target = orders[op["order_id"]]["target_id"]
            for writer_id, writer in writers:
                if writer_id != oid and orders[operations[writer_id]["order_id"]]["target_id"] == target and writer["end"] > row["start"]:
                    errors.append("full-source acceptance precedes a future write: " + oid)
    for oid in complete:
        op = operations[oid]
        if op["phase"] not in INDEPENDENT_PHASES:
            continue
        target = orders[op["order_id"]]["target_id"]
        later_writes = [row for writer_id, row in writers if orders[operations[writer_id]["order_id"]]["target_id"] == target]
        if later_writes and not any(operations[review_id]["phase"] in INDEPENDENT_PHASES
                                    and operations[review_id]["order_id"] == op["order_id"]
                                    and set(op["requirement_ids"]) <= set(operations[review_id]["requirement_ids"])
                                    and review["start"] >= max(row["end"] for row in later_writes)
                                    for review_id, review in chosen.items()):
            errors.append("future source changes need scheduled revalidation of completed acceptance: " + oid)
    ancestors = {}
    unresolved = set(operations)
    for _ in range(len(operations)):
        ready = [oid for oid in unresolved if all(edge["operation_id"] in ancestors for edge in operations[oid]["depends_on"])]
        if not ready:
            break
        for oid in ready:
            ancestors[oid] = set()
            for edge in operations[oid]["depends_on"]:
                ancestors[oid].add(edge["operation_id"])
                ancestors[oid].update(ancestors[edge["operation_id"]])
            unresolved.remove(oid)
    for index, (left_id, left) in enumerate(writers):
        target = orders[operations[left_id]["order_id"]]["target_id"]
        for right_id, right in writers[index + 1:]:
            if orders[operations[right_id]["order_id"]]["target_id"] != target or left["end"] <= right["start"] or right["end"] <= left["start"]:
                continue
            integrated = any(operations[iid]["phase"] == "integrate" and orders[operations[iid]["order_id"]]["target_id"] == target
                             and modes[iid, integration["mode_id"]]["writes"] and {left_id, right_id} <= ancestors.get(iid, set())
                             and integration["start"] >= max(left["end"], right["end"])
                             for iid, integration in chosen.items())
            if not integrated:
                errors.append("parallel source writes lack reserved downstream integration: " + left_id + ", " + right_id)
    # Sweep every renewable boundary, including calendar reductions while idle.
    for rid, resource in resources.items():
        jobs = [(row["start"], row["end"], modes[oid, row["mode_id"]]["demands"].get(rid, 0), oid)
                for oid, row in chosen.items() if modes[oid, row["mode_id"]]["demands"].get(rid, 0)]
        if resource["kind"] == "renewable":
            changes = {}
            for start, end, demand, _ in jobs:
                changes[start] = changes.get(start, 0) + demand
                changes[end] = changes.get(end, 0) - demand
            for span in resource["calendar"]:
                changes.setdefault(span["start"], 0)
                changes.setdefault(span["end"], 0)
            used = 0
            for at in sorted(changes):
                used += changes[at]
                if used > capacity_at(resource, at):
                    errors.append("renewable capacity exceeded: " + rid + " at " + str(at))
                    break
        elif resource["kind"] == "consumable":
            if resource["consumed"] + sum(demand for _, _, demand, _ in jobs) > resource["capacity"]:
                errors.append("consumable budget exceeded: " + rid)
        else:
            charges = [(charge["at"], charge["amount"]) for charge in resource["charges"]]
            charges.extend((start, demand) for start, _, demand, _ in jobs)
            # Historical overload before this snapshot cannot be undone. Only
            # current/future windows constrain new capacity.
            points = {p["now"]}
            points.update(at for at, _ in charges if at >= p["now"])
            points.update(at + resource["window_s"] for at, _ in charges if p["now"] <= at + resource["window_s"] <= p["horizon_end"])
            points.update(boundary for span in resource["calendar"] for boundary in (span["start"], span["end"])
                          if p["now"] <= boundary <= p["horizon_end"])
            for at in sorted(points):
                load = sum(amount for charged_at, amount in charges if at - resource["window_s"] < charged_at <= at)
                if load > capacity_at(resource, at):
                    errors.append("rolling-window quota exceeded: " + rid + " at " + str(at))
                    break
    order_completion = {}
    wip_events = {}
    packages = {row["order_id"] for row in p["planning_packages"]}
    for order in orders.values():
        members = [op for op in p["operations"] if op["order_id"] == order["id"]]
        resolved = all(op["id"] in complete or op["id"] in chosen for op in members)
        resolved = resolved and order["id"] not in packages and not any(op["id"] in uncertain for op in members)
        ends = [chosen[op["id"]]["end"] for op in members if op["id"] in chosen]
        observed = [event["observed_at"] for op in members if op["id"] in complete for event in op["events"].values()]
        completion = max(ends + observed + [order["accepted_at"] if order["accepted_at"] is not None else p["now"]]) if resolved else None
        order_completion[order["id"]] = completion
        if completion is not None:
            for op in members:
                if op["id"] in complete and any(not event_is_current(p, op, event, at=completion) for event in op["produces"]):
                    errors.append("completion evidence expires before modeled order acceptance: " + op["id"])
        starts = [chosen[op["id"]]["start"] for op in members if op["id"] in chosen]
        if order["accepted_at"] is not None:
            if not all(op["id"] in complete for op in members) or order["id"] in packages:
                errors.append("accepted order retains unresolved work: " + order["id"])
            continue
        if order["released_at"] is not None:
            starts.append(order["released_at"])
        if starts:
            start = max(p["now"], min(starts))
            end = completion if completion is not None else p["horizon_end"]
            if end > start:
                wip_events[start] = wip_events.get(start, 0) + 1
                wip_events[end] = wip_events.get(end, 0) - 1
    wip = 0
    for at in sorted(wip_events):
        wip += wip_events[at]
        if wip > p["policy"]["wip_limit"]:
            errors.append("order WIP capacity exceeded at " + str(at))
            break
    if plan.get("order_completion") != order_completion:
        errors.append("order_completion does not match all remaining work")
    claimed_bound = plan.get("lower_bound")
    if claimed_bound is not None and (type(claimed_bound) is not int or claimed_bound < p["now"]):
        errors.append("lower_bound must be an integer completion time or null")
    elif claimed_bound is not None:
        bound = _independent_lower_bound(p, operations, fixed, complete)
        if bound is None or claimed_bound > bound:
            errors.append("claimed lower bound is not supported by modeled path/resource assumptions")
    wakeup = plan.get("next_wakeup_at")
    if wakeup is not None and (type(wakeup) is not int or wakeup <= p["now"]):
        errors.append("next_wakeup_at must be a future time or null")
    return _result(errors, scope_complete, order_completion)


def _independent_lower_bound(p, operations, fixed, complete):
    earliest = {}
    remaining = set(operations)
    shortest = {}
    options = {}
    for oid, op in operations.items():
        available = [mode for mode in op["modes"] if mode["eligible"] and (mode["kind"] != "model" or mode["qualification_ref"]) and mode["duration_s"] is not None]
        options[oid] = available
        shortest[oid] = min((mode["duration_s"] + mode["setup_s"] for mode in available), default=None)
        if oid not in complete and oid not in fixed and shortest[oid] is None:
            return None
    for _ in range(len(operations)):
        ready = [oid for oid in remaining if all(edge["operation_id"] in earliest for edge in operations[oid]["depends_on"])]
        for oid in ready:
            op = operations[oid]
            if oid in complete:
                earliest[oid] = max(event["observed_at"] for event in op["events"].values())
            elif oid in fixed:
                earliest[oid] = fixed[oid]["end"]
            else:
                earliest[oid] = max([p["now"], op["not_before"]] + [earliest[edge["operation_id"]] for edge in op["depends_on"]]) + shortest[oid]
            remaining.remove(oid)
    bound = max([p["now"]] + list(earliest.values()))
    for resource in p["resources"]:
        if resource["kind"] != "renewable":
            continue
        peak = max([resource["capacity"]] + [span["capacity"] for span in resource["calendar"]])
        if peak == 0:
            continue
        energy = 0
        for oid, op in operations.items():
            if oid in complete:
                continue
            if oid in fixed:
                hold = fixed[oid]
                mode = next(mode for mode in op["modes"] if mode["id"] == hold["mode_id"])
                energy += max(0, hold["end"] - max(p["now"], hold["start"])) * mode["demands"].get(resource["id"], 0)
            else:
                energy += min((mode["duration_s"] + mode["setup_s"]) * mode["demands"].get(resource["id"], 0) for mode in options[oid])
        bound = max(bound, p["now"] + (energy + peak - 1) // peak)
    return bound


def _result(errors, scope_complete, order_completion):
    return {"valid": not errors, "errors": errors, "scope_complete": scope_complete,
            "order_completion": order_completion, "permission_granted": False,
            "program_completion_authorized": False}
