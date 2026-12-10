"""Deterministic finite-capacity serial schedule generation.

Serial describes construction, not execution: independent operations can overlap.
The heuristic uses authorized priority, due date, remaining downstream path,
waiting age and ID. Failure to place work is UNKNOWN, never an infeasibility proof.
"""
import hashlib
import math

from .production_schema import (
    IMPLEMENTER_PHASES, INDEPENDENT_PHASES, canonical_json, capacity_at,
    event_is_current, fixed_reservations, operation_is_complete, validate_problem,
)


def _eligible(mode):
    return mode["eligible"] and (mode["kind"] != "model" or bool(mode["qualification_ref"]))


def _duration(mode):
    return None if mode["duration_s"] is None else mode["duration_s"] + mode["setup_s"]


def _topological(p):
    ops = {op["id"]: op for op in p["operations"]}
    successors = {oid: [] for oid in ops}
    degrees = {oid: len({edge["operation_id"] for edge in op["depends_on"]}) for oid, op in ops.items()}
    for oid, op in ops.items():
        for predecessor in {edge["operation_id"] for edge in op["depends_on"]}:
            successors[predecessor].append(oid)
    ready = sorted(oid for oid, degree in degrees.items() if degree == 0)
    result = []
    for oid in ready:
        result.append(oid)
        for successor in sorted(successors[oid]):
            degrees[successor] -= 1
            if degrees[successor] == 0:
                ready.append(successor)
    return result, successors


def _integration_covers(p, left, right):
    """A declared integration must depend on both isolated write branches."""
    ancestors = {}
    ops = {op["id"]: op for op in p["operations"]}
    order_targets = {order["id"]: order["target_id"] for order in p["orders"]}
    topology, _ = _topological(p)
    target = order_targets[ops[left]["order_id"]]
    for oid in topology:
        ancestors[oid] = set()
        for edge in ops[oid]["depends_on"]:
            ancestors[oid].add(edge["operation_id"])
            ancestors[oid].update(ancestors[edge["operation_id"]])
        op = ops[oid]
        available = [mode for mode in op["modes"] if _eligible(mode)]
        if op["phase"] == "integrate" and order_targets[op["order_id"]] == target and left in ancestors[oid] and right in ancestors[oid] and available and all(mode["writes"] for mode in available):
            return True
    return False


def _completion(p, rows):
    complete = {op["id"] for op in p["operations"] if operation_is_complete(p, op)}
    unknown = {op["id"] for op in p["operations"] if op["state"] == "uncertain_execution"}
    unknown.update(row["operation_id"] for row in p["reservations"] if row["state"] == "uncertain_execution")
    packages = {row["order_id"] for row in p["planning_packages"]}
    result = {}
    for order in p["orders"]:
        members = [op for op in p["operations"] if op["order_id"] == order["id"]]
        if order["id"] in packages or any(op["id"] not in complete and op["id"] not in rows or op["id"] in unknown for op in members):
            result[order["id"]] = None
        else:
            ends = [rows[op["id"]]["end"] for op in members if op["id"] in rows]
            observed = [event["observed_at"] for op in members if op["id"] in complete for event in op["events"].values()]
            result[order["id"]] = max(ends + observed + [order["accepted_at"] if order["accepted_at"] is not None else p["now"]])
    return result


def _wip_fits(p, rows):
    completions = _completion(p, rows)
    changes = {}
    for order in p["orders"]:
        if order["accepted_at"] is not None:
            continue
        members = {op["id"] for op in p["operations"] if op["order_id"] == order["id"]}
        starts = [row["start"] for oid, row in rows.items() if oid in members]
        if order["released_at"] is not None:
            starts.append(order["released_at"])
        if not starts:
            continue
        start = max(p["now"], min(starts))
        end = completions[order["id"]] if completions[order["id"]] is not None else p["horizon_end"]
        if end > start:
            changes[start] = changes.get(start, 0) + 1
            changes[end] = changes.get(end, 0) - 1
    used = 0
    for at in sorted(changes):
        used += changes[at]
        if used > p["policy"]["wip_limit"]:
            return False
    return True


def _resource_fits(p, mode, start, end, rows, modes, resources):
    for rid, demand in mode["demands"].items():
        resource = resources[rid]
        jobs = [(row["start"], row["end"], modes[oid, row["mode_id"]]["demands"].get(rid, 0))
                for oid, row in rows.items() if modes[oid, row["mode_id"]]["demands"].get(rid, 0)]
        if resource["kind"] == "consumable":
            if resource["consumed"] + demand + sum(amount for _, _, amount in jobs) > resource["capacity"]:
                return False
        elif resource["kind"] == "renewable":
            boundaries = {start}
            for old_start, old_end, _ in jobs:
                if start < old_start < end:
                    boundaries.add(old_start)
                if start < old_end < end:
                    boundaries.add(old_end)
            boundaries.update(at for span in resource["calendar"] for at in (span["start"], span["end"]) if start < at < end)
            for at in boundaries:
                used = demand + sum(amount for old_start, old_end, amount in jobs if old_start <= at < old_end)
                if used > capacity_at(resource, at):
                    return False
        else:
            window = resource["window_s"]
            charges = [(row["at"], row["amount"]) for row in resource["charges"]]
            charges.extend((old_start, amount) for old_start, _, amount in jobs)
            boundaries = {start}
            boundaries.update(at for at, _ in charges if start < at < start + window)
            boundaries.update(at for span in resource["calendar"] for at in (span["start"], span["end"]) if start < at < min(start + window, p["horizon_end"] + 1))
            for at in boundaries:
                if demand + sum(amount for charged_at, amount in charges if at - window < charged_at <= at) > capacity_at(resource, at):
                    return False
    return True


def _slot(p, op, mode, earliest, rows, modes, resources):
    duration = _duration(mode)
    if duration is None:
        return None
    latest = p["horizon_end"] - duration
    if mode["valid_until"] is not None:
        latest = min(latest, mode["valid_until"] - duration)
    candidates = {earliest}
    # Capacity can become available only at an interval/calendar boundary or a
    # quota expiry. This finite set avoids per-second scanning of epoch times.
    candidates.update(row["end"] for row in rows.values())
    candidates.update(row["start"] for row in rows.values())
    for rid in mode["demands"]:
        resource = resources[rid]
        candidates.update(at for span in resource["calendar"] for at in (span["start"], span["end"]))
        if resource["kind"] == "quota":
            candidates.update(row["start"] + resource["window_s"] for oid, row in rows.items() if rid in modes[oid, row["mode_id"]]["demands"])
            candidates.update(charge["at"] + resource["window_s"] for charge in resource["charges"])
    blocked_intervals = []
    for rid, demand in mode["demands"].items():
        resource = resources[rid]
        if resource["kind"] != "renewable":
            continue
        changes = {earliest: 0, p["horizon_end"]: 0}
        for oid, row in rows.items():
            amount = modes[oid, row["mode_id"]]["demands"].get(rid, 0)
            if amount and row["end"] > earliest:
                begin, finish = max(earliest, row["start"]), min(p["horizon_end"], row["end"])
                changes[begin] = changes.get(begin, 0) + amount
                changes[finish] = changes.get(finish, 0) - amount
        for span in resource["calendar"]:
            for boundary in (span["start"], span["end"]):
                if earliest <= boundary <= p["horizon_end"]:
                    changes.setdefault(boundary, 0)
        used = 0
        times = sorted(changes)
        resource_blocks = []
        for at, following in zip(times, times[1:]):
            used += changes[at]
            if used + demand > capacity_at(resource, at):
                if resource_blocks and resource_blocks[-1][1] == at:
                    resource_blocks[-1] = (resource_blocks[-1][0], following)
                else:
                    resource_blocks.append((at, following))
        blocked_intervals.extend(resource_blocks)
    if mode["writes"]:
        order_targets = {order["id"]: order["target_id"] for order in p["orders"]}
        op_map = {operation["id"]: operation for operation in p["operations"]}
        for oid, row in rows.items():
            other = modes[oid, row["mode_id"]]
            if other["writes"] and other["workspace_resource"] != mode["workspace_resource"] and order_targets[op_map[oid]["order_id"]] == order_targets[op["order_id"]] and not _integration_covers(p, oid, op["id"]):
                blocked_intervals.append((row["start"], row["end"]))
    for start in sorted(at for at in candidates if earliest <= at <= latest):
        end = start + duration
        if any(start < blocked_end and end > blocked_start for blocked_start, blocked_end in blocked_intervals):
            continue
        if not _resource_fits(p, mode, start, end, rows, modes, resources):
            continue
        row = {"operation_id": op["id"], "mode_id": mode["id"], "actor": mode["actor"], "start": start, "end": end}
        if _wip_fits(p, {**rows, op["id"]: row}):
            return row
    return None


def _independence_allows(p, op, mode, rows, ops, modes, orders):
    target = orders[op["order_id"]]["target_id"]
    implementers = set().union(*(set(order["implementers"]) for order in orders.values() if order["target_id"] == target))
    reviewers = set()
    for oid, row in rows.items():
        selected = ops[oid]
        if orders[selected["order_id"]]["target_id"] != target:
            continue
        if selected["phase"] in IMPLEMENTER_PHASES:
            implementers.add(modes[oid, row["mode_id"]]["actor"])
        if selected["phase"] in INDEPENDENT_PHASES:
            reviewers.add(modes[oid, row["mode_id"]]["actor"])
    if op["phase"] in IMPLEMENTER_PHASES:
        implementers.add(mode["actor"])
    if op["phase"] in INDEPENDENT_PHASES:
        reviewers.add(mode["actor"])
    if implementers & reviewers or (op["phase"] in INDEPENDENT_PHASES and not implementers):
        return False
    # Avoid selecting an actor that removes the last independent method of a
    # future operation. This is a lookahead, not an infeasibility certificate.
    for future in ops.values():
        if future["id"] in rows or future["id"] == op["id"] or operation_is_complete(p, future):
            continue
        if orders[future["order_id"]]["target_id"] != target:
            continue
        candidates = [candidate for candidate in future["modes"] if _eligible(candidate)]
        if not candidates:
            continue
        forbidden = implementers if future["phase"] in INDEPENDENT_PHASES else reviewers if future["phase"] in IMPLEMENTER_PHASES else set()
        if forbidden and not any(candidate["actor"] not in forbidden for candidate in candidates):
            return False
    return True


def _lower_bound(p):
    ops = {op["id"]: op for op in p["operations"]}
    fixed = {row["operation_id"]: row for row in fixed_reservations(p)}
    earliest = {}
    topological, _ = _topological(p)
    for oid in topological:
        op = ops[oid]
        if operation_is_complete(p, op):
            earliest[oid] = max(event["observed_at"] for event in op["events"].values())
            continue
        if oid in fixed:
            earliest[oid] = fixed[oid]["end"]
            continue
        durations = [_duration(mode) for mode in op["modes"] if _eligible(mode) and _duration(mode) is not None]
        if not durations:
            return None
        before = max([p["now"], op["not_before"]] + [earliest[edge["operation_id"]] for edge in op["depends_on"]])
        earliest[oid] = before + min(durations)
    bound = max([p["now"]] + list(earliest.values()))
    for resource in p["resources"]:
        if resource["kind"] != "renewable":
            continue
        peak = max([resource["capacity"]] + [span["capacity"] for span in resource["calendar"]])
        if not peak:
            continue
        energy = 0
        for op in p["operations"]:
            if operation_is_complete(p, op):
                continue
            if op["id"] in fixed:
                hold = fixed[op["id"]]
                mode = next(mode for mode in op["modes"] if mode["id"] == hold["mode_id"])
                energy += max(0, hold["end"] - max(p["now"], hold["start"])) * mode["demands"].get(resource["id"], 0)
            else:
                possible = [_duration(mode) * mode["demands"].get(resource["id"], 0) for mode in op["modes"] if _eligible(mode) and _duration(mode) is not None]
                energy += min(possible, default=0)
        bound = max(bound, p["now"] + (energy + peak - 1) // peak)
    return bound


def _make_plan(p, rows, unscheduled, *, method="sgs", solver_status="FEASIBLE", diagnostics=None):
    incomplete_execution = any(op["state"] == "uncertain_execution" for op in p["operations"]) or any(row["state"] == "uncertain_execution" for row in p["reservations"])
    status = "partial" if unscheduled or p["planning_packages"] or incomplete_execution else "feasible"
    if unscheduled and not rows:
        status = "unknown"
    wakeups = [row["next_wakeup_at"] for row in unscheduled]
    wakeups.extend(row["start"] for row in rows.values() if row["start"] > p["now"])
    wakeups.extend(row["end"] for row in rows.values() if row["end"] > p["now"])
    wakeups.extend(max(p["now"] + 1, package["next_review_at"]) for package in p["planning_packages"])
    plan = {"schema_version": 1, "problem_id": p["id"], "input_digest": hashlib.sha256(canonical_json(p)).hexdigest(),
            "revision": p["revision"], "policy_snapshot": p["policy_snapshot"], "generated_at": p["now"],
            "method": method, "solver_status": solver_status, "status": status, "scope_complete": not p["planning_packages"],
            "reservations": sorted(rows.values(), key=lambda row: (row["start"], row["operation_id"])),
            "unscheduled": sorted(unscheduled, key=lambda row: row["operation_id"]),
            "order_completion": _completion(p, rows), "lower_bound": _lower_bound(p),
            "next_wakeup_at": min(wakeups) if wakeups else None,
            "permission_granted": False, "program_completion_authorized": False,
            "diagnostics": diagnostics or {}}
    completions = plan["order_completion"]
    weighted_tardiness = sum((order["priority"] + 1) * max(0, completions[order["id"]] - order["due_at"])
                            for order in p["orders"] if order["due_at"] is not None and completions[order["id"]] is not None)
    previous = {row["operation_id"]: row for row in p["reservations"]}
    disruption = sum(abs(row["start"] - previous[oid]["start"]) + int(row["mode_id"] != previous[oid]["mode_id"])
                     for oid, row in rows.items() if oid in previous)
    mode_map = {(op["id"], mode["id"]): mode for op in p["operations"] for mode in op["modes"]}
    commitment_tardiness = sum(max(0, completions[item["order_id"]] - item["due_at"])
                              for item in p["policy"].get("commitments", []) if completions[item["order_id"]] is not None)
    plan["objective"] = {"commitment_tardiness": commitment_tardiness, "weighted_tardiness": weighted_tardiness, "disruption": disruption,
                         "makespan": max([p["now"]] + [row["end"] for row in rows.values()]),
                         "cost": sum(mode_map[oid, row["mode_id"]]["cost"] for oid, row in rows.items())}
    plan["id"] = "plan-" + hashlib.sha256(canonical_json(plan)).hexdigest()
    return plan


def _build_sgs(p):
    ops = {op["id"]: op for op in p["operations"]}
    orders = {order["id"]: order for order in p["orders"]}
    modes = {(op["id"], mode["id"]): mode for op in p["operations"] for mode in op["modes"]}
    resources = {resource["id"]: resource for resource in p["resources"]}
    rows = {hold["operation_id"]: {"operation_id": hold["operation_id"], "mode_id": hold["mode_id"],
                                 "actor": modes[hold["operation_id"], hold["mode_id"]]["actor"], "start": hold["start"], "end": hold["end"]}
            for hold in fixed_reservations(p)}
    complete = {oid for oid, op in ops.items() if operation_is_complete(p, op)}
    uncertain = {op["id"] for op in p["operations"] if op["state"] == "uncertain_execution"}
    uncertain.update(row["operation_id"] for row in p["reservations"] if row["state"] == "uncertain_execution")
    topological, successors = _topological(p)
    lengths = {}
    for oid in reversed(topological):
        durations = [_duration(mode) for mode in ops[oid]["modes"] if _eligible(mode) and _duration(mode) is not None]
        own = 0 if oid in complete else min(durations, default=0)
        lengths[oid] = own + max([lengths[successor] for successor in successors[oid]] or [0])
    replay = p["policy"].get("replay", {})
    replay_order = {oid: rank for rank, oid in enumerate(replay.get("order", []))}
    commitments = {item["order_id"]: item["due_at"] for item in p["policy"].get("commitments", [])}
    def priority(oid):
        order = orders[ops[oid]["order_id"]]
        return (replay_order.get(oid, len(ops)), int(order["id"] not in commitments), commitments.get(order["id"], math.inf), -order["priority"], order["due_at"] if order["due_at"] is not None else math.inf,
                -lengths[oid], order["created_at"], oid)
    remaining = set(ops) - complete - rows.keys()
    reasons = {}
    decisions = []
    for _ in range(len(remaining)):
        placed = False
        for oid in sorted(remaining, key=priority):
            op = ops[oid]
            if op["state"] in {"blocked", "done", "running", "uncertain_execution"}:
                reasons[oid] = {"blocked": "blocked_by_host", "done": "stale_or_missing_completion_evidence",
                                "running": "running_without_capacity_hold", "uncertain_execution": "uncertain_execution_without_capacity_hold"}[op["state"]]
                continue
            earliest = max(p["now"], op["not_before"])
            dependent = False
            for edge in op["depends_on"]:
                producer = ops[edge["operation_id"]]
                source = (producer["events"][edge["event"]]["source_sha256"]
                          if producer["id"] not in rows and event_is_current(p, producer, edge["event"])
                          else orders[producer["order_id"]]["source_sha256"])
                if edge.get("source_sha256", source) != source:
                    reasons[oid] = "stale_dependency_source"
                    dependent = True
                    break
                if producer["id"] in rows and producer["id"] not in uncertain:
                    earliest = max(earliest, rows[producer["id"]]["end"])
                elif event_is_current(p, producer, edge["event"]):
                    earliest = max(earliest, producer["events"][edge["event"]]["observed_at"])
                else:
                    reasons[oid] = "waiting_for_" + edge["event"] + ":" + producer["id"]
                    dependent = True
                    break
            if not dependent and op["phase"] in INDEPENDENT_PHASES:
                target = orders[op["order_id"]]["target_id"]
                for writer in ops.values():
                    if writer["id"] == oid or orders[writer["order_id"]]["target_id"] != target or not any(mode["writes"] and _eligible(mode) for mode in writer["modes"]):
                        continue
                    if writer["id"] in rows:
                        selected_writer = modes[writer["id"], rows[writer["id"]]["mode_id"]]
                        if selected_writer["writes"]:
                            earliest = max(earliest, rows[writer["id"]]["end"])
                    elif writer["id"] not in complete:
                        dependent = True
                        reasons[oid] = "waiting_for_current_source_after_write:" + writer["id"]
                        break
            if dependent:
                continue
            qualified = [mode for mode in op["modes"] if _eligible(mode)
                         and (oid not in replay.get("modes", {}) or replay["modes"][oid] == mode["id"])]
            if not qualified:
                reasons[oid] = "no_qualified_eligible_mode"
                continue
            known = [mode for mode in qualified if _duration(mode) is not None]
            if not known:
                reasons[oid] = "unknown_duration"
                continue
            independent = [mode for mode in known if _independence_allows(p, op, mode, rows, ops, modes, orders)]
            if not independent:
                reasons[oid] = "independent_actor_unavailable"
                continue
            candidates = []
            for mode in independent:
                row = _slot(p, op, mode, earliest, rows, modes, resources)
                if row is not None:
                    if any(edge["operation_id"] not in rows and not event_is_current(p, ops[edge["operation_id"]], edge["event"], at=row["start"]) for edge in op["depends_on"]):
                        reasons[oid] = "dependency_evidence_expires_before_dispatch"
                        continue
                    candidates.append((row["end"], row["start"], mode["cost"], mode["id"], row))
            if not candidates:
                reasons[oid] = "no_slot_within_horizon_resources_quota_wip_or_qualification"
                continue
            chosen = min(candidates, key=lambda candidate: candidate[:4])[-1]
            rows[oid] = chosen
            remaining.remove(oid)
            decisions.append({"operation_id": oid, "priority": orders[op["order_id"]]["priority"],
                              "due_at": orders[op["order_id"]]["due_at"], "remaining_path_s": lengths[oid],
                              "waiting_since": orders[op["order_id"]]["created_at"]})
            placed = True
            break
        if not placed:
            break
    wakeup = p["now"] + p["policy"]["dispatch_grace_s"]
    future = [row["end"] for row in rows.values() if row["end"] > p["now"]]
    future.extend(span["start"] for resource in p["resources"] for span in resource["calendar"] if span["start"] > p["now"])
    if future:
        wakeup = min(wakeup, min(future))
    unscheduled = [{"operation_id": oid, "reason": reasons.get(oid, "dependency_or_capacity_unresolved"), "next_wakeup_at": wakeup} for oid in remaining]
    plan = _make_plan(p, rows, unscheduled, solver_status="UNKNOWN" if remaining or uncertain else "FEASIBLE",
                      diagnostics={"selection_policy": ["authorized_commitment_due", "priority_desc", "due_at", "remaining_path_desc", "waiting_age", "id"],
                                   "decisions": decisions, "optimality_proven": False,
                                   "lower_bound_assumptions": "fixed modeled durations, declared calendars and capacities; not a physical delivery guarantee"})
    from .schedule_verify import verify_schedule
    verification = verify_schedule(p, plan)
    plan["verification"] = verification
    if not verification["valid"]:
        plan["status"] = "unknown"
        plan["solver_status"] = "UNKNOWN"
        plan["diagnostics"]["constraint_conflicts"] = verification["errors"]
    return _seal_plan(plan)


def _seal_plan(plan):
    plan.pop("id", None)
    plan["id"] = "plan-" + hashlib.sha256(canonical_json(plan)).hexdigest()
    return plan


def build_schedule(problem, *, method="sgs", max_seconds=1.0):
    """Build a finite plan and retain every unresolved operation.

    CP-SAT is optional. Unknown/timeout/dependency absence falls back to the
    independently checked deterministic schedule. No method grants dispatch.
    """
    p = validate_problem(problem)
    if method not in {"sgs", "cp-sat", "cp_sat"}:
        raise ValueError("method must be sgs or cp-sat")
    if type(max_seconds) not in (int, float) or not math.isfinite(max_seconds) or max_seconds <= 0 or max_seconds > 60:
        raise ValueError("max_seconds must be finite and in (0, 60]")
    if method != "sgs":
        from .scheduling_cp import optimize_schedule
        return optimize_schedule(p, max_seconds=float(max_seconds))
    return _build_sgs(p)
