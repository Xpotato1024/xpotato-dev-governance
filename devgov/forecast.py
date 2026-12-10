"""Conditional production forecasts and evidence-based commitment assessment.

The scheduler is rerun for every joint duration/risk draw, including review,
integration, calendars, reservations and order WIP.  Quantiles are calculated
from those completion times, never by adding operation quantiles.  Input records
are host observations: this module checks bindings, not their authenticity, and
never authorizes execution or a delivery commitment.

Forecast data v1 uses ``observations`` keyed by estimate_key/task_family/
profile_id/scope_class. ``duration_s`` excludes setup; an accepted observation is
time to the accepted operation result. Failed/timed_out observations include
their elapsed duration and optionally observed ``recovery_s``. Censored records
have an unresolved tail. ``scenarios`` supply ``samples_s`` for an otherwise
unobserved estimate or explicit ``recovery_samples_s`` for unresolved tails.
Recovery occupies the same resources: rework on different resources must be
represented by real operations. Each scenario needs an evidence/assumption ref.

``shared_risks`` are drawn once per simulation. Duration risks affect every
listed operation together; outage risks set listed renewable resources to zero
capacity for their stated interval. ``residuals`` optionally provide remaining
duration samples for a running operation at an exact elapsed/source/time binding.
Otherwise empirical total durations are conditioned on exceeding elapsed work;
an unsupported tail stays unknown.

Calibration records retain forecasts issued before a held-out outcome, their
training IDs/cutoff, exact model/data/policy/method/cohort, source/scope bindings,
and quantiles. Coverage is measured from distinct held-out outcomes. One-sided
95% exact binomial lower bounds describe sampling uncertainty under independent,
representative outcomes; they cannot establish those assumptions or guarantee a
future result. A supplied ``calibrated: true`` has no effect.
"""
from collections import Counter, defaultdict
from copy import deepcopy
import hashlib
import math
import random
import re

from .production_schema import (canonical_json, capacity_at, fixed_reservations,
                                operation_is_complete, problem_digest,
                                validate_problem)


_SHA = re.compile(r"^[0-9a-f]{64}$")
_OUTCOMES = {"accepted", "failed", "timed_out", "censored"}
_MIN_CALIBRATION_OUTCOMES = 20
_ALPHA = 0.05
_AUTHORITY = {"permission_granted": False, "commitment_authorized": False,
              "program_completion_authorized": False}


def _need(condition, message):
    if not condition:
        raise ValueError(message)


def _text(value, label):
    _need(isinstance(value, str) and value.strip(), label + " must be nonblank text")
    return value


def _integer(value, label, minimum=None):
    _need(type(value) is int and abs(value) <= 2 ** 53, label + " must be an integer")
    _need(minimum is None or value >= minimum, label + " is below its minimum")
    return value


def _number(value, label, minimum=0, maximum=None):
    _need(type(value) in (int, float) and math.isfinite(value) and value >= minimum,
          label + " must be a finite number")
    _need(maximum is None or value <= maximum, label + " exceeds its maximum")
    return value


def _strings(value, label, *, nonempty=False):
    _need(isinstance(value, list) and all(isinstance(x, str) and x.strip() for x in value),
          label + " must be a string array")
    _need(len(value) == len(set(value)) and (value or not nonempty),
          label + " must contain distinct IDs")
    return value


def _samples(value, label, *, nonempty=True):
    _need(isinstance(value, list) and (value or not nonempty), label + " must be a duration array")
    for duration in value:
        _integer(duration, label, 1)
    return value


def _validate_data(data, problem):
    _need(isinstance(data, dict), "forecast data must be an object")
    canonical_json(data)
    result = deepcopy(data)
    result.setdefault("schema_version", 1)
    _need(type(result["schema_version"]) is int and result["schema_version"] == 1,
          "forecast data schema_version must be 1")
    for key in ("model_version", "data_version", "scope_class"):
        result.setdefault(key, "unspecified")
        _text(result[key], "forecast " + key)
    for key in ("observations", "scenarios", "shared_risks", "residuals", "calibration_records"):
        result.setdefault(key, [])
        _need(isinstance(result[key], list) and all(isinstance(row, dict) for row in result[key]),
              "forecast " + key + " must be an object array")
    ids = set()
    for row in result["observations"]:
        for key in ("id", "estimate_key", "task_family", "profile_id", "scope_class", "evidence_ref"):
            _text(row.get(key), "observation." + key)
        _need(row["id"] not in ids, "duplicate observation ID")
        ids.add(row["id"])
        _integer(row.get("duration_s"), "observation.duration_s", 1)
        _integer(row.get("observed_at"), "observation.observed_at")
        _need(row.get("outcome") in _OUTCOMES, "unknown observation outcome")
        if row.get("recovery_s") is not None:
            _integer(row["recovery_s"], "observation.recovery_s", 0)
            _need(row["outcome"] in {"failed", "timed_out"},
                  "only resolved failed/timed_out observations have observed recovery_s")
    keys = set()
    for row in result["scenarios"]:
        _text(row.get("estimate_key"), "scenario.estimate_key")
        _text(row.get("evidence_ref"), "scenario.evidence_ref")
        _need(row["estimate_key"] not in keys, "duplicate scenario estimate_key")
        keys.add(row["estimate_key"])
        _need("samples_s" in row or "recovery_samples_s" in row, "scenario needs duration samples")
        for key in ("samples_s", "recovery_samples_s"):
            if key in row:
                _samples(row[key], "scenario." + key)
    operations = {op["id"] for op in problem["operations"]}
    resources = {resource["id"]: resource for resource in problem["resources"]}
    ids = set()
    for row in result["shared_risks"]:
        _text(row.get("id"), "risk.id")
        _need(row["id"] not in ids, "duplicate shared risk ID")
        ids.add(row["id"])
        _text(row.get("evidence_ref"), "risk.evidence_ref")
        _number(row.get("probability"), "risk.probability", maximum=1)
        row.setdefault("kind", "duration")
        if row["kind"] == "duration":
            _strings(row.get("operation_ids"), "risk.operation_ids", nonempty=True)
            _need(set(row["operation_ids"]) <= operations, "risk names unknown operation")
            row.setdefault("delay_s", 0)
            row.setdefault("multiplier", 1)
            _integer(row["delay_s"], "risk.delay_s", 0)
            _number(row["multiplier"], "risk.multiplier", minimum=1)
        elif row["kind"] == "outage":
            _strings(row.get("resource_ids"), "risk.resource_ids", nonempty=True)
            _need(all(rid in resources and resources[rid]["kind"] == "renewable"
                      for rid in row["resource_ids"]), "outages require known renewable resources")
            _integer(row.get("start_at"), "risk.start_at")
            _integer(row.get("duration_s"), "risk.duration_s", 1)
        else:
            raise ValueError("unknown shared risk kind")
    ids = set()
    for row in result["residuals"]:
        _need(row.get("operation_id") in operations and row["operation_id"] not in ids,
              "residual operation is missing or duplicated")
        ids.add(row["operation_id"])
        _text(row.get("evidence_ref"), "residual.evidence_ref")
        _integer(row.get("elapsed_s"), "residual.elapsed_s", 0)
        _integer(row.get("observed_at"), "residual.observed_at")
        _need(isinstance(row.get("source_sha256"), str) and _SHA.fullmatch(row["source_sha256"]),
              "residual.source_sha256 must be a digest")
        _samples(row.get("samples_s"), "residual.samples_s")
    return result


def _binomial_lower(successes, total, alpha=_ALPHA):
    """Exact one-sided binomial coverage lower bound, solved in log space."""
    if not total or not successes:
        return 0.0
    if successes == total:
        return alpha ** (1 / total)
    logs = [math.lgamma(total + 1) - math.lgamma(k + 1) - math.lgamma(total - k + 1)
            for k in range(successes, total + 1)]
    low, high = 0.0, successes / total
    for _ in range(50):
        middle = (low + high) / 2
        terms = [coefficient + k * math.log(middle) + (total - k) * math.log1p(-middle)
                 for coefficient, k in zip(logs, range(successes, total + 1))]
        peak = max(terms)
        log_tail = peak + math.log(sum(math.exp(term - peak) for term in terms))
        if log_tail < math.log(alpha):
            low = middle
        else:
            high = middle
    return (low + high) / 2


def _cohort(problem, order_id, data):
    operations = [op for op in problem["operations"] if op["order_id"] == order_id]
    return {"scope_class": data["scope_class"],
            "task_families": sorted({op["task_family"] for op in operations}),
            "profile_ids": sorted({mode["profile_id"] for op in operations for mode in op["modes"]
                                   if mode["eligible"]})}


def _modeled_acceptance(problem, order):
    """A terminal release must account for the actual order-acceptance event."""
    identifier = order.get("acceptance_operation_id")
    operations = {op["id"]: op for op in problem["operations"]}
    release = operations.get(identifier) if isinstance(identifier, str) else None
    reason = None
    if release is None:
        reason = "missing_acceptance_operation"
    elif (release["order_id"] != order["id"] or release["phase"] != "release"
          or "independent_acceptance" not in release["produces"]
          or not set(order["required_ids"]) <= set(release["requirement_ids"])):
        reason = "acceptance_operation_does_not_cover_release_scope"
    else:
        ancestors, pending = set(), [edge["operation_id"] for edge in release["depends_on"]]
        while pending:
            predecessor = pending.pop()
            if predecessor not in ancestors:
                ancestors.add(predecessor)
                pending.extend(edge["operation_id"] for edge in operations[predecessor]["depends_on"])
        if any(op["order_id"] == order["id"] and op["id"] != identifier
               and not operation_is_complete(problem, op) and op["id"] not in ancestors
               for op in operations.values()):
            reason = "acceptance_operation_does_not_follow_all_remaining_work"
        elif operation_is_complete(problem, release) and order["accepted_at"] is None:
            reason = "completed_release_without_atomic_order_acceptance"
    return {"modeled": reason is None, "operation_id": identifier, "reason": reason}


def _calibration(problem, data, method):
    observation_ids = {row["id"] for row in data["observations"]}
    observation_times = {row["id"]: row["observed_at"] for row in data["observations"]}
    seen_records, seen_outcomes, accepted, rejected = set(), set(), [], []
    for index, row in enumerate(data["calibration_records"]):
        reasons = []
        try:
            for key in ("id", "outcome_id", "model_version", "data_version", "scope_class", "method",
                        "policy_snapshot", "forecast_scope_version", "outcome_scope_version", "evidence_ref"):
                _text(row.get(key), "calibration." + key)
            for key in ("issued_at", "observed_at", "training_cutoff_at"):
                _integer(row.get(key), "calibration." + key)
            outcome = row.get("outcome", "accepted")
            _need(outcome in _OUTCOMES, "invalid calibration outcome")
            if outcome == "accepted":
                _integer(row.get("actual_completion_at"), "calibration.actual_completion_at")
            else:
                _need(row.get("actual_completion_at") is None,
                      "unfinished calibration outcome cannot have an accepted completion time")
            for key in ("task_families", "profile_ids", "training_observation_ids"):
                _strings(row.get(key), "calibration." + key)
            for key in ("forecast_source_sha256", "outcome_source_sha256"):
                _need(isinstance(row.get(key), str) and _SHA.fullmatch(row[key]), "invalid calibration source digest")
            quantiles = row.get("quantiles")
            _need(isinstance(quantiles, dict) and quantiles, "calibration quantiles required")
            parsed = []
            for key, when in quantiles.items():
                probability = float(key)
                _need(math.isfinite(probability) and 0 < probability < 1, "invalid calibration quantile")
                _integer(when, "calibration quantile time")
                _need(when >= row["issued_at"], "calibration quantile predates issue")
                parsed.append((probability, when))
            parsed.sort()
            _need(len({q for q, _ in parsed}) == len(parsed)
                  and all(a[1] <= b[1] for a, b in zip(parsed, parsed[1:])),
                  "calibration quantiles must increase")
            if row["id"] in seen_records or row["outcome_id"] in seen_outcomes:
                reasons.append("duplicate_forecast_or_outcome")
            seen_records.add(row["id"])
            seen_outcomes.add(row["outcome_id"])
            for key, expected in (("model_version", data["model_version"]),
                                  ("data_version", data["data_version"]),
                                  ("policy_snapshot", problem["policy_snapshot"]), ("method", method),
                                  ("scope_class", data["scope_class"])):
                if row[key] != expected or expected.lower() in {"unspecified", "latest", "default", "unknown"}:
                    reasons.append("mismatched_" + key)
            if not (row["training_cutoff_at"] < row["issued_at"] < row["observed_at"] <= problem["now"]):
                reasons.append("not_a_past_held_out_forecast")
            if outcome == "accepted" and not (row["issued_at"] < row["actual_completion_at"] <= row["observed_at"]):
                reasons.append("not_a_past_held_out_forecast")
            if row["outcome_id"] in observation_ids or row["outcome_id"] in row["training_observation_ids"]:
                reasons.append("training_outcome_leakage")
            if any(observation_times.get(identifier, row["training_cutoff_at"]) > row["training_cutoff_at"]
                   for identifier in row["training_observation_ids"]):
                reasons.append("training_cutoff_leakage")
            if (row["forecast_source_sha256"] != row["outcome_source_sha256"]
                    or row["forecast_scope_version"] != row["outcome_scope_version"]):
                reasons.append("changed_source_or_scope")
        except (ValueError, TypeError, OverflowError) as exc:
            reasons.append("invalid_record: " + str(exc))
        if reasons:
            rejected.append({"id": row.get("id", "record-" + str(index)), "reasons": reasons})
        else:
            accepted.append(row)
    orders = {}
    for order in problem["orders"]:
        cohort = _cohort(problem, order["id"], data)
        records = [row for row in accepted if row["scope_class"] == cohort["scope_class"]
                   and sorted(row["task_families"]) == cohort["task_families"]
                   and sorted(row["profile_ids"]) == cohort["profile_ids"]]
        levels = defaultdict(list)
        for row in records:
            for probability, when in row["quantiles"].items():
                if row.get("outcome", "accepted") == "accepted":
                    covered = row["actual_completion_at"] <= when
                else:
                    covered = False if row["observed_at"] >= when else None
                levels[str(float(probability))].append(covered)
        coverage = {}
        for probability, outcomes in sorted(levels.items(), key=lambda pair: float(pair[0])):
            count, covered = len(outcomes), sum(value is True for value in outcomes)
            lower = _binomial_lower(covered, count)
            coverage[probability] = {"sample_count": count, "covered_count": covered,
                                     "unknown_count": sum(value is None for value in outcomes),
                                     "observed_coverage": covered / count,
                                     "coverage_lower_bound": lower,
                                     "supported": count >= _MIN_CALIBRATION_OUTCOMES and lower >= float(probability)}
        supported = [float(q) for q, value in coverage.items() if value["supported"]]
        orders[order["id"]] = {"cohort": cohort, "status": "supported" if supported else "uncalibrated",
                                "quantile_coverage": coverage, "supported_probability_levels": supported,
                                "record_ids": [row["id"] for row in records]}
    return {"status": "supported" if orders and all(value["status"] == "supported" for value in orders.values())
            else "uncalibrated", "orders": orders, "rejected_records": rejected,
            "minimum_distinct_outcomes": _MIN_CALIBRATION_OUTCOMES,
            "confidence_level": 1 - _ALPHA,
            "assumptions": ["independent representative held-out outcomes",
                            "host-authenticated observations and forecast issue times"],
            "accuracy_established": False}


def _distribution(op, mode, data, now):
    records = [row for row in data["observations"]
               if row["estimate_key"] == mode["estimate_key"] and row["task_family"] == op["task_family"]
               and row["profile_id"] == mode["profile_id"] and row["scope_class"] == data["scope_class"]
               and row["observed_at"] <= now]
    scenario = next((row for row in data["scenarios"] if row["estimate_key"] == mode["estimate_key"]), {})
    values = []
    if records:
        for row in records:
            duration = row["duration_s"]
            if row["outcome"] == "accepted":
                values.append((duration, None))
            elif row.get("recovery_s") is not None:
                values.append((duration + row["recovery_s"], None))
            else:
                # Each observation retains equal mass, including unresolved tails.
                values.append((None, {"elapsed_s": duration,
                                      "recovery_samples_s": scenario.get("recovery_samples_s", [])}))
    elif scenario.get("samples_s"):
        values = [(value, None) for value in scenario["samples_s"]]
    elif mode["duration_s"] is not None:
        values = [(mode["duration_s"], None)]
    else:
        values = [(None, None)]
    return values, {"operation_id": op["id"], "mode_id": mode["id"], "estimate_key": mode["estimate_key"],
                    "task_family": op["task_family"], "profile_id": mode["profile_id"],
                    "observation_ids": [row["id"] for row in records],
                    "outcome_counts": dict(sorted(Counter(row["outcome"] for row in records).items())),
                    "sample_count": len(records), "scenario_ref": scenario.get("evidence_ref"),
                    "duration_basis": "empirical" if records else "scenario" if scenario.get("samples_s")
                    else "fixed_estimate" if mode["duration_s"] is not None else "unknown"}


def _draw_duration(values, setup, elapsed, rng):
    # Condition known totals on survival. Unresolved observations cannot be
    # thrown away merely because their lower bound is shorter than elapsed.
    possible = []
    for duration, tail in values:
        if duration is None and tail and tail["recovery_samples_s"]:
            weight = 1 / len(tail["recovery_samples_s"])
            possible.extend((tail["elapsed_s"] + recovery, weight) for recovery in tail["recovery_samples_s"]
                            if tail["elapsed_s"] + recovery + setup > elapsed)
        elif duration is None or duration + setup > elapsed:
            possible.append((duration, 1))
    if not possible:
        return None
    draw = rng.random() * sum(weight for _, weight in possible)
    for duration, weight in possible:
        draw -= weight
        if draw < 0:
            return duration
    return possible[-1][0]


def _outage(resource, start, end):
    boundaries = {start, end}
    for span in resource["calendar"]:
        boundaries.update((span["start"], span["end"]))
    points = sorted(boundaries)
    calendar = []
    for left, right in zip(points, points[1:]):
        capacity = 0 if start <= left < end else capacity_at(resource, left)
        if calendar and calendar[-1]["end"] == left and calendar[-1]["capacity"] == capacity:
            calendar[-1]["end"] = right
        else:
            calendar.append({"start": left, "end": right, "capacity": capacity})
    resource["calendar"] = calendar


def _summary(samples, due_at):
    known = sorted(value for value in samples if value is not None)
    unknown = len(samples) - len(known)
    quantiles = {str(q): known[max(0, math.ceil(q * len(known)) - 1)] if known and not unknown else None
                 for q in (0.5, 0.9, 0.95)}
    on_time = sum(value <= due_at for value in known) if due_at is not None else None
    return {"status": "conditional" if not unknown else "unknown", "simulation_count": len(samples),
            "completed_samples": len(known), "unknown_samples": unknown,
            "completion_samples": samples, "conditional_quantiles": quantiles,
            "known_completion_range": {"earliest": min(known), "latest": max(known)} if known else None,
            "requested_due_at": due_at,
            "on_time_probability": on_time / len(samples) if on_time is not None and not unknown else None,
            "on_time_probability_bounds": {"lower": on_time / len(samples),
                                             "upper": (on_time + unknown) / len(samples)} if on_time is not None else None,
            "monte_carlo_lower_bound": _binomial_lower(on_time, len(samples)) if on_time is not None else None}


def forecast_report_digest(report):
    """Integrity binding only; a digest is not an observation signature."""
    return hashlib.sha256(canonical_json({key: value for key, value in report.items()
                                          if key not in {"id", "forecast_digest"}})).hexdigest()


def _plan_identity(plan):
    return "plan-" + hashlib.sha256(canonical_json({key: value for key, value in plan.items()
                                                    if key != "id"})).hexdigest()


def forecast_completion(problem, data, *, simulations=200, seed=0, method="sgs", plan=None):
    """Forecast all remaining work using joint samples and actual scheduling.

    ``plan`` may provide an exact retained schedule. Its seal, full input binding
    and constraints are checked before use; no optimizer rebuild replaces it.
    Its selected modes, construction order and reserved start floors are replayed
    for every sample. ``method`` chooses a baseline only when no plan is given.

    Unknown tails retain their simulation mass. No percentile/probability is
    reported as a complete distribution when scope or any sampled completion is
    unknown. Complete data and baseline snapshots permit deterministic replay at
    commitment assessment. A public digest alone cannot authenticate samples.
    """
    from .scheduling import build_schedule
    from .schedule_verify import verify_schedule

    p = validate_problem(problem)
    d = _validate_data(data, p)
    _integer(simulations, "simulations", 1)
    _need(simulations <= 10000, "simulations exceed the bounded forecast limit of 10000")
    _integer(seed, "seed")
    _text(method, "method")
    rng = random.Random(seed)
    orders = {order["id"]: order for order in p["orders"]}
    fixed = {row["operation_id"]: row for row in fixed_reservations(p)}
    if plan is not None:
        _need(isinstance(plan, dict), "forecast plan must be an object")
    baseline = deepcopy(plan) if plan is not None else build_schedule(p, method=method, max_seconds=0.05)
    _need(baseline.get("id") == _plan_identity(baseline), "forecast baseline plan integrity mismatch")
    baseline_valid = verify_schedule(p, baseline)["valid"]
    _need(plan is None or baseline_valid, "forecast baseline plan failed independent verification")
    _need(baseline.get("method") in {"sgs", "cp-sat", "sgs-fallback"}, "unsupported forecast baseline method")
    method = "sgs" if baseline["method"] == "sgs" else "cp-sat"
    baseline_modes = {row["operation_id"]: row["mode_id"] for row in baseline["reservations"]}
    baseline_starts = {row["operation_id"]: row["start"] for row in baseline["reservations"]}
    decision_order = [row["operation_id"] for row in baseline.get("diagnostics", {}).get("decisions", [])]
    decision_order.extend(row["operation_id"] for row in sorted(baseline["reservations"],
                          key=lambda row: (row["start"], row["end"], row["operation_id"]))
                          if row["operation_id"] not in decision_order)
    distributions, provenance = {}, []
    for op in p["operations"]:
        if operation_is_complete(p, op):
            continue
        for mode in op["modes"]:
            values, source = _distribution(op, mode, d, p["now"])
            distributions[(op["id"], mode["id"])] = values
            provenance.append(source)
    residuals = {row["operation_id"]: row for row in d["residuals"]}
    samples = {oid: [] for oid in orders}
    program_samples, scenario_issues, risk_counts = [], Counter(), Counter()
    for _ in range(simulations):
        sampled = deepcopy(p)
        sampled["policy"]["replay"] = {"order": decision_order, "modes": baseline_modes}
        sampled_fixed = {row["operation_id"]: row for row in sampled["reservations"]}
        issues = set()
        if not baseline_valid:
            issues.add("baseline_schedule_not_verified")
        active_risks = [risk for risk in d["shared_risks"] if rng.random() < risk["probability"]]
        for risk in active_risks:
            risk_counts[risk["id"]] += 1
            if risk["kind"] == "outage":
                for resource in sampled["resources"]:
                    if resource["id"] in risk["resource_ids"]:
                        _outage(resource, risk["start_at"], risk["start_at"] + risk["duration_s"])
        for op in sampled["operations"]:
            if operation_is_complete(p, op):
                continue
            if op["id"] not in baseline_modes:
                issues.add("no_baseline_dispatch_mode:" + op["id"])
                continue
            # A delayed or optimized reservation cannot be silently replaced by
            # an earlier hypothetical dispatch when assessing its commitment.
            op["not_before"] = max(op["not_before"], baseline_starts[op["id"]])
            if op["state"] == "uncertain_execution":
                issues.add("uncertain_execution:" + op["id"])
                continue
            reservation = fixed.get(op["id"])
            running = op["state"] == "running" or bool(reservation and reservation["state"] == "running")
            if running and reservation is None:
                issues.add("running_without_reservation:" + op["id"])
                continue
            elapsed = max(0, p["now"] - reservation["start"]) if running else 0
            available = False
            for mode in op["modes"]:
                if mode["id"] != baseline_modes[op["id"]]:
                    mode["eligible"] = False
                    continue
                if not mode["eligible"] and not (reservation and reservation["mode_id"] == mode["id"]):
                    continue
                if running and reservation["mode_id"] != mode["id"]:
                    continue
                residual = residuals.get(op["id"]) if running else None
                if residual and (residual["elapsed_s"] != elapsed or residual["observed_at"] != p["now"]
                                 or residual["source_sha256"] != orders[op["order_id"]]["source_sha256"]):
                    issues.add("stale_residual:" + op["id"])
                    continue
                if residual:
                    duration = elapsed + rng.choice(residual["samples_s"]) - mode["setup_s"]
                    if duration < 1:
                        duration = None
                else:
                    duration = _draw_duration(distributions[(op["id"], mode["id"])], mode["setup_s"], elapsed, rng)
                if duration is None:
                    mode["duration_s"] = None
                    mode["eligible"] = False
                    if reservation and reservation["mode_id"] == mode["id"]:
                        issues.add("unknown_fixed_duration:" + op["id"])
                    continue
                remaining = duration + mode["setup_s"] - elapsed
                for risk in active_risks:
                    if risk["kind"] == "duration" and op["id"] in risk["operation_ids"]:
                        remaining = math.ceil(remaining * risk["multiplier"]) + risk["delay_s"]
                duration = elapsed + remaining - mode["setup_s"]
                mode["duration_s"] = duration
                available = True
                if reservation and reservation["mode_id"] == mode["id"]:
                    sampled_fixed[op["id"]]["end"] = reservation["start"] + duration + mode["setup_s"]
            if not available:
                issues.add("unknown_or_ineligible_duration:" + op["id"])
        if issues:
            completion = {oid: None for oid in orders}
        else:
            try:
                sampled_plan = build_schedule(sampled, method="sgs", max_seconds=0.05)
                verification = verify_schedule(sampled, sampled_plan)
            except ValueError as exc:
                issues.add("sample_schedule_error:" + str(exc))
                completion = {oid: None for oid in orders}
            else:
                if not verification["valid"]:
                    issues.add("sample_schedule_not_verified")
                    completion = {oid: None for oid in orders}
                else:
                    completion = {oid: sampled_plan["order_completion"].get(oid) for oid in orders}
                    for item in sampled_plan.get("unscheduled", []):
                        issues.add("unscheduled:" + item["operation_id"] + ":" + item["reason"])
        # An unresolved planning package can never disappear behind a known DAG.
        for package in p["planning_packages"]:
            completion[package["order_id"]] = None
            issues.add("unresolved_scope:" + package["id"])
        for oid in orders:
            samples[oid].append(completion[oid])
        program_samples.append(max(completion.values(), default=p["now"])
                               if all(value is not None for value in completion.values()) else None)
        scenario_issues.update(issues)
    summaries = {oid: _summary(values, orders[oid]["due_at"]) for oid, values in samples.items()}
    calibration = _calibration(p, d, method)
    used_ids = {identifier for row in provenance for identifier in row["observation_ids"]}
    acceptance = {oid: _modeled_acceptance(p, order) for oid, order in orders.items()}
    for oid, summary in summaries.items():
        summary["calibration_status"] = calibration["orders"][oid]["status"]
        summary["order_acceptance"] = acceptance[oid]
    report = {"schema_version": 1, "problem_id": p["id"], "input_digest": problem_digest(p),
              "revision": p["revision"], "policy_snapshot": p["policy_snapshot"], "generated_at": p["now"],
              "source_bindings": {oid: {key: order[key] for key in ("revision", "source_sha256", "scope_version")}
                                  for oid, order in orders.items()},
              "model_version": d["model_version"], "data_version": d["data_version"],
              "data_digest": hashlib.sha256(canonical_json(d)).hexdigest(), "data_snapshot": d,
              "settings": {"simulations": simulations, "seed": seed, "method": method,
                           "simulation_policy": "sgs_replay"}, "baseline_plan_id": baseline["id"],
              "baseline_plan": baseline,
              "status": "conditional" if all(value is not None for value in program_samples) else "unknown",
              "scope_complete": not bool(p["planning_packages"]),
              "delivery_scope_complete": not bool(p["planning_packages"])
                                         and all(row["modeled"] for row in acceptance.values()),
              "interpretation": "conditional_graph_completion_not_a_delivery_guarantee",
              "order_completion": summaries, "program_completion": _summary(program_samples, None),
              "duration_provenance": provenance, "calibration": calibration,
              "excluded_observations": [{"id": row["id"], "reason": "future_observation"
                                         if row["observed_at"] > p["now"] else "no_matching_estimate_cohort"}
                                        for row in d["observations"] if row["id"] not in used_ids],
              "risk_occurrences": dict(sorted(risk_counts.items())),
              "scenario_issues": [{"reason": reason, "simulation_count": count}
                                   for reason, count in sorted(scenario_issues.items())],
              "assumptions": ["all required remaining operations and dependencies are represented",
                              "resources, calendars and host eligibility remain as modeled",
                              "unmodeled scope growth and unrecorded common causes are excluded",
                              "recovery samples occupy the operation's stated resources",
                              "exact baseline modes, construction priority and reserved start floors are replayed",
                              "earliest-fit backfill assumes sampled occupancy is known; operational uncertainty needs validation",
                              "frozen reservation conflicts remain unresolved scenarios"], **_AUTHORITY}
    report["forecast_digest"] = forecast_report_digest(report)
    report["id"] = "forecast-" + report["forecast_digest"]
    return report


def assess_commitment(problem, plan, forecast, order_id, due_at, *, min_probability):
    """Assess a stated risk rule; return eligibility, never authorization.

    The supplied forecast must bind this exact verified plan and complete input.
    Calibration and, before supporting a commitment, the complete deterministic
    simulation are recomputed from retained evidence. A resealed caller-edited
    distribution is not computational evidence. The chosen risk
    level must be supported by both historical coverage and finite simulation
    evidence. Unknown scope/tails, stale observations or an invalid plan fail
    closed; a qualified authorizer must separately adopt any baseline.
    """
    from .schedule_verify import verify_schedule

    p = validate_problem(problem)
    _integer(due_at, "due_at")
    _number(min_probability, "min_probability", maximum=1)
    _need(min_probability > 0, "min_probability must be greater than zero")
    _need(isinstance(plan, dict) and isinstance(forecast, dict), "plan and forecast must be objects")
    _need(order_id in {order["id"] for order in p["orders"]}, "unknown commitment order")
    reasons = []
    digest = problem_digest(p)
    if plan.get("input_digest") != digest:
        reasons.append("stale_plan_binding")
    if forecast.get("input_digest") != digest:
        reasons.append("stale_forecast_binding")
    bindings = {"schema_version": 1, "problem_id": p["id"], "revision": p["revision"],
                "policy_snapshot": p["policy_snapshot"], "generated_at": p["now"],
                "source_bindings": {order["id"]: {key: order[key] for key in
                                    ("revision", "source_sha256", "scope_version")} for order in p["orders"]}}
    if any(forecast.get(key) != value for key, value in bindings.items()):
        reasons.append("stale_forecast_metadata")
    try:
        valid_report = forecast.get("forecast_digest") == forecast_report_digest(forecast)
        valid_report = valid_report and forecast.get("id") == "forecast-" + forecast["forecast_digest"]
    except (ValueError, TypeError):
        valid_report = False
    if not valid_report:
        reasons.append("forecast_integrity_mismatch")
    verification = verify_schedule(p, plan)
    if not verification["valid"] or plan.get("status") != "feasible":
        reasons.append("no_verified_feasible_plan")
    if plan.get("id") != _plan_identity(plan):
        reasons.append("plan_integrity_mismatch")
    if forecast.get("baseline_plan_id") != plan.get("id") or forecast.get("baseline_plan") != plan:
        reasons.append("forecast_plan_binding_mismatch")
    if p["planning_packages"] or not plan.get("scope_complete") or not forecast.get("scope_complete"):
        reasons.append("unknown_scope")
    order = next(order for order in p["orders"] if order["id"] == order_id)
    acceptance = _modeled_acceptance(p, order)
    if not acceptance["modeled"]:
        reasons.append("unmodeled_order_acceptance:" + acceptance["reason"])
    settings = forecast.get("settings", {})
    if not isinstance(settings, dict):
        settings = {}
    try:
        _integer(settings.get("simulations"), "simulations", 1)
        _need(settings["simulations"] <= 10000, "forecast replay simulation limit exceeded")
        _integer(settings.get("seed"), "seed")
        _need(settings.get("method") in {"sgs", "cp-sat"}
              and settings.get("simulation_policy") == "sgs_replay", "unsupported forecast replay settings")
    except ValueError:
        reasons.append("invalid_forecast_replay_settings")
    calibrated = None
    try:
        data = _validate_data(forecast.get("data_snapshot"), p)
        if any(forecast.get(key) != data[key] for key in ("model_version", "data_version")):
            reasons.append("forecast_model_version_mismatch")
        if hashlib.sha256(canonical_json(data)).hexdigest() != forecast.get("data_digest"):
            reasons.append("forecast_data_digest_mismatch")
        calibrated = _calibration(p, data, settings.get("method"))
        if calibrated != forecast.get("calibration"):
            reasons.append("calibration_evidence_mismatch")
    except (ValueError, TypeError, KeyError):
        reasons.append("missing_or_invalid_calibration_evidence")
    summary = forecast.get("order_completion", {}).get(order_id, {})
    values = summary.get("completion_samples", [])
    valid_values = (isinstance(values, list) and bool(values)
                    and len(values) == settings.get("simulations")
                    and all(value is None or type(value) is int for value in values))
    probability, lower, supported_levels = None, None, []
    if not valid_values or any(value is None for value in values):
        reasons.append("unknown_completion_distribution")
    else:
        count = sum(value <= due_at for value in values)
        probability = count / len(values)
        lower = _binomial_lower(count, len(values))
        if lower < min_probability:
            reasons.append("conditional_probability_below_risk_rule")
    if calibrated:
        supported_levels = calibrated["orders"][order_id]["supported_probability_levels"]
    usable = [level for level in supported_levels if level >= min_probability
              and lower is not None and lower >= level]
    if not usable:
        reasons.append("insufficient_held_out_calibration_for_risk_rule")
    replay_verified = False
    if not reasons:
        try:
            replay = forecast_completion(p, data, simulations=settings["simulations"], seed=settings["seed"],
                                         method=settings["method"], plan=plan)
            replay_verified = replay["forecast_digest"] == forecast["forecast_digest"]
        except (ValueError, TypeError, KeyError):
            replay_verified = False
        if not replay_verified:
            reasons.append("forecast_replay_mismatch")
    return {"schema_version": 1, "status": "eligible" if not reasons else "unsupported",
            "supported": not reasons, "order_id": order_id, "due_at": due_at,
            "min_probability": min_probability, "conditional_on_time_probability": probability,
            "simulation_probability_lower_bound": lower,
            "calibrated_probability_level": min(usable) if usable else None,
            "model_feasibility": plan.get("status", "unknown"),
            "forecast_replay_verified": replay_verified,
            "plan_id": plan.get("id"), "forecast_id": forecast.get("id"),
            "input_digest": digest, "reasons": sorted(set(reasons)),
            "authorization_required": True, **_AUTHORITY}
