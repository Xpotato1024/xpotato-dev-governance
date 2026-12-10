"""Optional bounded CP-SAT model, followed by the separate plan verifier.

All selected modes use optional intervals. Renewable calendars and rolling
quota charge intervals use cumulative constraints; orders use one WIP interval
from admission through their last operation. Optimization is lexicographic.
"""
import hashlib
import time

from .production_schema import (
    IMPLEMENTER_PHASES, INDEPENDENT_PHASES, canonical_json, capacity_at,
    event_is_current, fixed_reservations, operation_is_complete,
)
from .scheduling import _build_sgs, _duration, _eligible, _integration_covers, _make_plan, _seal_plan


MAX_CP_OPERATIONS = 300
MAX_CP_MODE_PAIRS = 100000


def _optimize_schedule(p, *, max_seconds):
    started = time.monotonic()
    fallback = _build_sgs(p)
    settings = {"seed": 0, "num_search_workers": 1, "max_seconds": max_seconds,
                "max_operations": MAX_CP_OPERATIONS, "max_mode_pairs": MAX_CP_MODE_PAIRS,
                "cost_scale": 1000000, "objective_order": ["commitment_tardiness", "weighted_tardiness", "disruption", "makespan", "cost"]}
    def use_fallback(reason, solver_status="UNKNOWN", **extra):
        fallback["method"] = "sgs-fallback"
        fallback["diagnostics"]["optimization"] = {"status": solver_status, "reason": reason, "settings": settings, **extra}
        return _seal_plan(fallback)
    try:
        import ortools
        from ortools.sat.python import cp_model
    except ImportError:
        return use_fallback("optional ortools dependency is not installed", "UNAVAILABLE")
    settings["solver_version"] = ortools.__version__
    ops = {op["id"]: op for op in p["operations"]}
    orders = {order["id"]: order for order in p["orders"]}
    fixed = {row["operation_id"]: row for row in fixed_reservations(p)}
    complete = {oid for oid, op in ops.items() if operation_is_complete(p, op)}
    pending = [op for op in p["operations"] if op["id"] not in complete]
    if len(pending) > MAX_CP_OPERATIONS:
        return use_fallback("bounded CP-SAT model operation limit reached")
    if not pending:
        return use_fallback("no remaining operations to optimize", "NOT_NEEDED")
    if p["planning_packages"] or any(op["state"] in {"blocked", "done", "uncertain_execution"} for op in pending):
        return use_fallback("unresolved scope, blocked work or execution cannot be converted to deterministic durations")
    if any(row["state"] == "uncertain_execution" for row in fixed.values()):
        return use_fallback("uncertain execution retains its capacity hold")
    if any(op["state"] == "running" and op["id"] not in fixed for op in pending):
        return use_fallback("running execution has no authoritative capacity hold")
    if p["policy"].get("replay"):
        return use_fallback("replay policy uses deterministic dispatch order")
    current_implementers = {}
    for order in p["orders"]:
        current_implementers.setdefault(order["target_id"], set()).update(order["implementers"])
    candidates = {}
    for op in pending:
        if time.monotonic() - started >= max_seconds:
            return use_fallback("optimization budget exhausted during input preparation")
        target = orders[op["order_id"]]["target_id"]
        if op["phase"] in INDEPENDENT_PHASES and not current_implementers[target] and not any(
            future["phase"] in IMPLEMENTER_PHASES and orders[future["order_id"]]["target_id"] == target for future in pending
        ):
            return use_fallback("independent review has unknown implementer identities")
        for edge in op["depends_on"]:
            producer = ops[edge["operation_id"]]
            source = (producer["events"][edge["event"]]["source_sha256"]
                      if producer["id"] in complete and event_is_current(p, producer, edge["event"])
                      else orders[producer["order_id"]]["source_sha256"])
            if edge.get("source_sha256", source) != source:
                return use_fallback("dependency source binding is stale")
            if producer["id"] in complete and not event_is_current(p, producer, edge["event"]):
                return use_fallback("completed predecessor lacks current typed evidence")
        modes = [mode for mode in op["modes"] if _eligible(mode) and
                 (_duration(mode) is not None or op["id"] in fixed and op["state"] == "running")]
        if op["phase"] in INDEPENDENT_PHASES:
            modes = [mode for mode in modes if mode["actor"] not in current_implementers[target]]
        if op["id"] in fixed:
            modes = [mode for mode in modes if mode["id"] == fixed[op["id"]]["mode_id"]]
        if not modes:
            return use_fallback("unknown duration or no qualified independent execution mode")
        candidates[op["id"]] = modes
    mode_count = sum(len(modes) for modes in candidates.values())
    if mode_count * mode_count > MAX_CP_MODE_PAIRS:
        return use_fallback("bounded CP-SAT mode-pair limit reached")
    model = cp_model.CpModel()
    now, horizon = p["now"], p["horizon_end"]
    lower = min([now] + [row["start"] for row in fixed.values()])
    starts, ends, selected, intervals = {}, {}, {}, {}
    for op in pending:
        if time.monotonic() - started >= max_seconds:
            return use_fallback("optimization budget exhausted during model construction")
        oid = op["id"]
        hold = fixed.get(oid)
        starts[oid] = model.new_int_var(hold["start"] if hold else max(now, op["not_before"]),
                                      hold["start"] if hold else horizon, "start:" + oid)
        ends[oid] = model.new_int_var(hold["end"] if hold else now, hold["end"] if hold else horizon, "end:" + oid)
        choices = []
        for mode in candidates[oid]:
            key = (oid, mode["id"])
            present = model.new_bool_var("select:" + oid + ":" + mode["id"])
            selected[key] = present
            choices.append(present)
            live = hold and (hold["state"] == "running" or op["state"] == "running")
            duration = hold["end"] - hold["start"] if live else _duration(mode)
            intervals[key] = model.new_optional_interval_var(starts[oid], duration, ends[oid], present, "operation:" + oid + ":" + mode["id"])
            if mode["valid_until"] is not None:
                model.add(ends[oid] <= mode["valid_until"]).only_enforce_if(present)
        model.add_exactly_one(choices)
        if hold:
            model.add(starts[oid] >= op["not_before"])
    for op in pending:
        for edge in op["depends_on"]:
            if edge["operation_id"] in ends:
                model.add(starts[op["id"]] >= ends[edge["operation_id"]])
            else:
                evidence = ops[edge["operation_id"]]["events"][edge["event"]]
                model.add(starts[op["id"]] >= evidence["observed_at"])
                if evidence.get("expires_at") is not None:
                    model.add(starts[op["id"]] < evidence["expires_at"])
    for implementation in pending:
        if time.monotonic() - started >= max_seconds:
            return use_fallback("optimization budget exhausted during identity constraints")
        if implementation["phase"] not in IMPLEMENTER_PHASES:
            continue
        target = orders[implementation["order_id"]]["target_id"]
        for review in pending:
            if review["phase"] not in INDEPENDENT_PHASES or orders[review["order_id"]]["target_id"] != target:
                continue
            for worker in candidates[implementation["id"]]:
                for reviewer in candidates[review["id"]]:
                    if worker["actor"] == reviewer["actor"]:
                        model.add(selected[implementation["id"], worker["id"]] + selected[review["id"], reviewer["id"]] <= 1)
    write_choices = [(op, mode) for op in pending for mode in candidates[op["id"]] if mode["writes"]]
    for writer, write_mode in write_choices:
        target = orders[writer["order_id"]]["target_id"]
        for review in pending:
            if review["id"] != writer["id"] and review["phase"] in INDEPENDENT_PHASES and orders[review["order_id"]]["target_id"] == target:
                model.add(starts[review["id"]] >= ends[writer["id"]]).only_enforce_if(selected[writer["id"], write_mode["id"]])
    for index, (left, left_mode) in enumerate(write_choices):
        if time.monotonic() - started >= max_seconds:
            return use_fallback("optimization budget exhausted during source constraints")
        for right, right_mode in write_choices[index + 1:]:
            if left["id"] != right["id"] and orders[left["order_id"]]["target_id"] == orders[right["order_id"]]["target_id"] and not _integration_covers(p, left["id"], right["id"]):
                model.add_no_overlap([intervals[left["id"], left_mode["id"]], intervals[right["id"], right_mode["id"]]])
    # A quota start charge occupies capacity for exactly window_s seconds.
    # This models every rolling window without discretizing epoch seconds.
    for resource in p["resources"]:
        if time.monotonic() - started >= max_seconds:
            return use_fallback("optimization budget exhausted during resource constraints")
        rid = resource["id"]
        if resource["kind"] == "consumable":
            model.add(sum(mode["demands"].get(rid, 0) * selected[oid, mode["id"]]
                          for oid, modes in candidates.items() for mode in modes) + resource["consumed"] <= resource["capacity"])
            continue
        cap = max([resource["capacity"]] + [span["capacity"] for span in resource["calendar"]])
        use_intervals, demands = [], []
        for oid, modes in candidates.items():
            for mode in modes:
                amount = mode["demands"].get(rid, 0)
                if not amount:
                    continue
                key = oid, mode["id"]
                if resource["kind"] == "renewable":
                    interval = intervals[key]
                elif oid in fixed:
                    charge_start = max(now, fixed[oid]["start"])
                    charge_end = min(horizon, fixed[oid]["start"] + resource["window_s"])
                    if charge_end <= charge_start:
                        continue
                    interval = model.new_optional_interval_var(charge_start, charge_end - charge_start, charge_end, selected[key], "quota-fixed:" + rid + ":" + oid)
                else:
                    charge_end = model.new_int_var(now, horizon, "quota-end:" + rid + ":" + oid + ":" + mode["id"])
                    model.add_min_equality(charge_end, [starts[oid] + resource["window_s"], horizon])
                    size = model.new_int_var(0, min(resource["window_s"], horizon - now), "quota-size:" + rid + ":" + oid + ":" + mode["id"])
                    model.add(size == charge_end - starts[oid])
                    interval = model.new_optional_interval_var(starts[oid], size, charge_end, selected[key], "quota:" + rid + ":" + oid + ":" + mode["id"])
                use_intervals.append(interval)
                demands.append(amount)
        if resource["kind"] == "quota":
            for index, charge in enumerate(resource["charges"]):
                end = min(horizon, charge["at"] + resource["window_s"])
                if end > now:
                    use_intervals.append(model.new_interval_var(now, end - now, end, "quota-history:" + rid + ":" + str(index)))
                    demands.append(charge["amount"])
        domain_start = lower if resource["kind"] == "renewable" else now
        boundaries = {domain_start, horizon}
        boundaries.update(at for span in resource["calendar"] for at in (span["start"], span["end"]) if domain_start < at < horizon)
        times = sorted(boundaries)
        for index, (start, end) in enumerate(zip(times, times[1:])):
            unavailable = cap - capacity_at(resource, start)
            if unavailable:
                use_intervals.append(model.new_interval_var(start, end - start, end, "calendar:" + rid + ":" + str(index)))
                demands.append(unavailable)
        if use_intervals:
            model.add_cumulative(use_intervals, demands, cap)
    order_ends, wip_intervals = {}, []
    for order in p["orders"]:
        members = [op for op in pending if op["order_id"] == order["id"]]
        if not members:
            order_ends[order["id"]] = now
            continue
        end = model.new_int_var(now, horizon, "order-end:" + order["id"])
        model.add_max_equality(end, [ends[op["id"]] for op in members] + [now])
        order_ends[order["id"]] = end
        for completed in p["operations"]:
            if completed["order_id"] == order["id"] and completed["id"] in complete:
                for evidence in completed["events"].values():
                    if evidence.get("expires_at") is not None:
                        model.add(end < evidence["expires_at"])
        if order["accepted_at"] is not None:
            model.add(False)
            continue
        first = model.new_int_var(min(lower, order["released_at"] or lower), horizon, "order-first:" + order["id"])
        begin_candidates = [starts[op["id"]] for op in members]
        if order["released_at"] is not None:
            begin_candidates.append(order["released_at"])
        model.add_min_equality(first, begin_candidates)
        begin = model.new_int_var(now, horizon, "order-start:" + order["id"])
        model.add_max_equality(begin, [first, now])
        duration = model.new_int_var(0, horizon - now, "order-span:" + order["id"])
        model.add(duration == end - begin)
        wip_intervals.append(model.new_interval_var(begin, duration, end, "order-wip:" + order["id"]))
    if wip_intervals:
        model.add_cumulative(wip_intervals, [1] * len(wip_intervals), p["policy"]["wip_limit"])
    objectives = []
    def lateness(identifier, end, due):
        late = model.new_int_var(0, max(0, horizon - due), identifier)
        model.add_max_equality(late, [0, end - due])
        return late
    commitments = [lateness("commitment:" + row["order_id"], order_ends[row["order_id"]], row["due_at"])
                   for row in p["policy"].get("commitments", [])]
    if commitments:
        objectives.append(("commitment_tardiness", sum(commitments)))
    tardiness = [(order["priority"] + 1) * lateness("tardy:" + order["id"], order_ends[order["id"]], order["due_at"])
                 for order in p["orders"] if order["due_at"] is not None]
    if tardiness:
        objectives.append(("weighted_tardiness", sum(tardiness)))
    shifts = []
    for old in p["reservations"]:
        oid = old["operation_id"]
        if oid not in starts or oid in fixed:
            continue
        shift = model.new_int_var(0, max(abs(horizon - old["start"]), abs(lower - old["start"])), "disruption:" + oid)
        model.add_abs_equality(shift, starts[oid] - old["start"])
        shifts.append(shift)
        if (oid, old["mode_id"]) in selected:
            shifts.append(1 - selected[oid, old["mode_id"]])
    if shifts:
        objectives.append(("disruption", sum(shifts)))
    makespan = model.new_int_var(now, horizon, "makespan")
    model.add_max_equality(makespan, list(ends.values()) + [now])
    objectives.append(("makespan", makespan))
    costs = [round(mode["cost"] * settings["cost_scale"]) * selected[oid, mode["id"]]
             for oid, modes in candidates.items() for mode in modes if mode["cost"]]
    if costs:
        objectives.append(("cost", sum(costs)))
    # Capture the normalized model text as well as solver settings/input digest.
    # Its stable bytes can be reproduced from this pinned implementation.
    settings["model_sha256"] = hashlib.sha256(str(model.proto).encode("utf-8")).hexdigest()
    best_rows, stage_results = None, []
    try:
        model_errors = model.validate()
        if model_errors:
            return use_fallback("CP-SAT model could not be represented: " + model_errors, "MODEL_INVALID")
        for stage, objective in objectives:
            remaining = max_seconds - (time.monotonic() - started)
            if remaining <= 0:
                break
            model.minimize(objective)
            solver = cp_model.CpSolver()
            solver.parameters.max_time_in_seconds = remaining
            solver.parameters.num_search_workers = 1
            solver.parameters.random_seed = 0
            status = solver.solve(model)
            name = solver.status_name(status)
            stage_results.append({"objective": stage, "status": name, "wall_time_s": solver.wall_time,
                                  "best_bound": solver.best_objective_bound,
                                  "objective_value": solver.objective_value if status in (cp_model.OPTIMAL, cp_model.FEASIBLE) else None})
            if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
                best_rows = {}
                for oid, modes in candidates.items():
                    mode = next(mode for mode in modes if solver.value(selected[oid, mode["id"]]))
                    best_rows[oid] = {"operation_id": oid, "mode_id": mode["id"], "actor": mode["actor"],
                                      "start": solver.value(starts[oid]), "end": solver.value(ends[oid])}
                if status != cp_model.OPTIMAL:
                    break
                model.add(objective == round(solver.objective_value))
            elif status == cp_model.INFEASIBLE:
                if best_rows is not None:
                    return use_fallback("later lexicographic model unexpectedly infeasible", "MODEL_INVALID", stages=stage_results)
                if fallback["status"] == "feasible" and fallback["verification"]["valid"]:
                    return use_fallback("solver model conflicts with independently valid feasible schedule", "MODEL_INVALID", stages=stage_results)
                fallback["method"] = "cp-sat"
                fallback["solver_status"] = "INFEASIBLE"
                fallback["status"] = "infeasible"
                fallback["diagnostics"]["optimization"] = {"status": "INFEASIBLE", "settings": settings, "stages": stage_results,
                                                               "proof_scope": "declared deterministic durations, resources, WIP, source and identity policy"}
                return _seal_plan(fallback)
            else:
                break
    except (ValueError, TypeError, OverflowError, RuntimeError) as exc:
        return use_fallback("bounded optimizer rejected model: " + str(exc), "MODEL_INVALID", stages=stage_results)
    if best_rows is None:
        return use_fallback("optimization budget exhausted before a feasible candidate", stages=stage_results)
    optimized_all = len(stage_results) == len(objectives) and all(stage["status"] == "OPTIMAL" for stage in stage_results)
    plan = _make_plan(p, best_rows, [], method="cp-sat", solver_status="OPTIMAL" if optimized_all else "FEASIBLE",
                      diagnostics={"optimality_proven": optimized_all, "optimization": {"settings": settings, "stages": stage_results},
                                   "lower_bound_assumptions": "declared deterministic model; not a physical delivery guarantee"})
    from .schedule_verify import verify_schedule
    plan["verification"] = verify_schedule(p, plan)
    if not plan["verification"]["valid"]:
        return use_fallback("independent verifier rejected optimizer candidate", "MODEL_INVALID", errors=plan["verification"]["errors"], stages=stage_results)
    return _seal_plan(plan)


def optimize_schedule(p, *, max_seconds):
    """Keep numeric/model construction failures inside the optional boundary."""
    try:
        return _optimize_schedule(p, max_seconds=max_seconds)
    except (ValueError, TypeError, OverflowError, RuntimeError) as exc:
        fallback = _build_sgs(p)
        fallback["method"] = "sgs-fallback"
        fallback["diagnostics"]["optimization"] = {
            "status": "MODEL_INVALID", "reason": "optimizer representation error: " + str(exc),
            "settings": {"max_seconds": max_seconds, "seed": 0, "num_search_workers": 1}}
        return _seal_plan(fallback)
