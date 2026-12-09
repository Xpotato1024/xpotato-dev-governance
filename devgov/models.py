"""Task-specific qualification and cost/latency routing, separate from authority."""
from datetime import datetime, timezone
import hashlib
import math
import statistics
import time

from .core import canonical, require
from .continuity import instant, nonblank


PROFILE_FIELDS = ("model_id", "model_version", "harness_version", "reasoning_effort", "execution_channel")
TASK_FIELDS = ("target_id", "revision", "snapshot", "task_class", "task_family", "evaluation_suite_version")
CLASSES = {"T0", "T1", "T2", "T3"}
ROLE_CLASSES = {
    "worker": CLASSES, "independent_reviewer": CLASSES, "resident_agent": CLASSES,
    "orchestrator": {"T0", "T1"}, "runner": {"D0"}, "policy_engine": {"D0"},
    "machine_reconciler": {"D0"},
}


def number(value, label, minimum=0, maximum=None):
    require(type(value) in {int, float} and math.isfinite(value) and value >= minimum,
            f"invalid {label}")
    require(maximum is None or value <= maximum, f"invalid {label}")
    return value


def strings(value, label, *, empty=True):
    require(isinstance(value, list) and (empty or value) and all(nonblank(x) for x in value)
            and len(value) == len(set(value)), f"invalid {label}")
    return set(value)


def validate_profile(profile):
    require(isinstance(profile, dict) and nonblank(profile.get("id")), "invalid profile")
    require(all(nonblank(profile.get(k)) for k in PROFILE_FIELDS), "profile must pin model/version/harness/effort/channel")
    require(profile["model_version"].lower() not in {"latest", "default", "unknown"}, "model revision must be pinned")
    roles = strings(profile.get("roles"), "profile roles", empty=False)
    classes = strings(profile.get("task_classes"), "profile task classes", empty=False)
    require(classes <= CLASSES and roles <= set(ROLE_CLASSES), "unknown profile class or role")
    require(all(classes & ROLE_CLASSES[role] for role in roles), "profile role cannot serve declared classes")
    strings(profile.get("capabilities", []), "profile capabilities")
    strings(profile.get("data_policies", ["public"]), "profile data policies", empty=False)
    require(type(profile.get("context_tokens")) is int and profile["context_tokens"] > 0, "invalid profile context limit")
    for key, default in (("max_output_tokens", 4096), ("max_input_bytes", 4 * 1024 * 1024)):
        require(type(profile.get(key, default)) is int and profile.get(key, default) > 0, "invalid profile " + key)
    require(nonblank(profile.get("actor")), "profile execution actor required")
    require(type(profile.get("max_concurrency", 1)) is int and profile.get("max_concurrency", 1) > 0,
            "invalid concurrency")
    require(isinstance(profile.get("transport"), dict), "profile transport required")
    return profile


def profile_digest(profile):
    validate_profile(profile)
    return hashlib.sha256(canonical(profile)).hexdigest()


def recovery_action(cause, attempts, max_attempts=2):
    require(type(attempts) is int and attempts >= 0 and type(max_attempts) is int and max_attempts > 0,
            "invalid retry budget")
    actions = {"L0": "relay_undelegated_decision", "L1": "review_specification", "L2": "review_policy",
               "L4": "independent_oracle_review", "L5": "recover_delivery"}
    if cause in actions:
        action = actions[cause]
    elif cause == "L3B":
        action = "repair_execution" if attempts < max_attempts else "replan_or_investigate"
    elif cause == "L3A":
        action = "retry_or_select_qualified_fallback" if attempts < max_attempts else "replan_or_investigate"
    else:
        action = "investigate_cause"
    return {"action": action, "cause": cause, "permission_granted": False,
            "switch_model_eligible": action == "retry_or_select_qualified_fallback"}


def choose_profile(task, profiles, evaluations, availability, now, verify_evaluation=None):
    """Select only an exact, independently authenticated qualification.

    verify_evaluation(envelope, expected_binding, now) is a trust-boundary callback
    returning actor/roles/payload. Unsigned metrics cannot establish qualification.
    Availability is a caller-supplied operational snapshot, not authorization.
    """
    require(isinstance(task, dict), "task must be an object")
    clock = instant(now)
    role, task_class = task.get("role"), task.get("task_class")
    require(role in ROLE_CLASSES and task_class in ROLE_CLASSES[role], "task role/class mismatch")
    if task_class == "D0":
        return {"status": "deterministic", "execution_kind": "machine", "selected_profile_id": None,
                "fallback_profile_ids": [], "permission_granted": False}
    require(all(nonblank(task.get(k)) for k in TASK_FIELDS), "versioned task qualification binding required")
    require(isinstance(profiles, list) and isinstance(evaluations, list) and isinstance(availability, list), "routing inputs must be arrays")
    by_id = {}
    for profile in profiles:
        validate_profile(profile)
        require(profile["id"] not in by_id, "duplicate profile ID")
        by_id[profile["id"]] = profile
    observations = {}
    for observation in availability:
        require(isinstance(observation, dict) and nonblank(observation.get("profile_id")), "invalid availability")
        require(observation["profile_id"] not in observations, "duplicate availability")
        observations[observation["profile_id"]] = observation
    caps = strings(task.get("required_capabilities", []), "required capabilities")
    allowed = strings(task.get("allowed_profile_ids", sorted(by_id)), "allowed profiles")
    excluded = strings(task.get("excluded_profile_ids", []), "excluded profiles")
    channels = strings(task.get("allowed_channels", sorted({p["execution_channel"] for p in profiles})), "allowed channels")
    implementers = strings(task.get("implementers", []), "implementers")
    require(type(task.get("context_tokens", 0)) is int and task.get("context_tokens", 0) >= 0, "invalid task context")
    for key in ("output_tokens", "input_bytes"):
        require(type(task.get(key, 0)) is int and task.get(key, 0) >= 0, "invalid task " + key)
    min_samples = task.get("min_samples", 1)
    require(type(min_samples) is int and min_samples > 0, "invalid minimum evaluation samples")
    minimum_acceptance = number(task.get("min_acceptance_rate", 1), "minimum acceptance", 0, 1)
    maximum_violations = number(task.get("max_contract_violation_rate", 0), "maximum violations", 0, 1)
    maximum_tool_failures = number(task.get("max_tool_failure_rate", 0), "maximum tool failures", 0, 1)
    budget = number(task.get("max_cost", 1000000), "task cost budget")
    deadline = number(task.get("max_latency_s", 86400), "task latency budget")
    time_value = number(task.get("cost_per_second", 0), "latency value")
    cost_unit = task.get("cost_unit", "USD")
    require(nonblank(cost_unit), "cost unit required")
    candidates, rejected = [], []
    failure = task.get("failure")
    if failure is not None:
        require(isinstance(failure, dict), "failure must be an object")
        recovery = recovery_action(failure.get("cause"), failure.get("attempts", 0), task.get("max_attempts", 2))
        if not recovery["switch_model_eligible"]:
            return {"status": "needs_diagnosis", "recovery": recovery, "selected_profile_id": None,
                    "fallback_profile_ids": [], "permission_granted": False}
    for identifier, profile in sorted(by_id.items()):
        reasons = []
        digest = profile_digest(profile)
        if identifier not in allowed or identifier in excluded:
            reasons.append("profile_not_allowed")
        if role not in profile["roles"] or task_class not in profile["task_classes"]:
            reasons.append("role_or_class_mismatch")
        if not caps <= set(profile.get("capabilities", [])):
            reasons.append("missing_capability")
        if profile["context_tokens"] < task.get("context_tokens", 0):
            reasons.append("context_limit")
        if profile.get("max_output_tokens", 4096) < task.get("output_tokens", 0):
            reasons.append("output_token_limit")
        if profile.get("max_input_bytes", 4 * 1024 * 1024) < task.get("input_bytes", 0):
            reasons.append("input_byte_limit")
        if profile["execution_channel"] not in channels or task.get("data_policy", "public") not in profile.get("data_policies", ["public"]):
            reasons.append("channel_or_data_policy")
        if role == "independent_reviewer" and profile["actor"] in implementers:
            reasons.append("self_review")
        observation = observations.get(identifier, {})
        try:
            fresh = (observation.get("available") is True and observation.get("profile_digest") == digest
                     and instant(observation["observed_at"]) <= clock < instant(observation["expires_at"]))
            active = observation.get("active_count", 0)
            fresh = fresh and type(active) is int and 0 <= active < profile.get("max_concurrency", 1)
            queue_s = number(observation.get("queue_delay_s", 0), "queue delay")
        except (KeyError, TypeError, ValueError):
            fresh, queue_s = False, 0
        if not fresh:
            reasons.append("unavailable_or_stale")
        qualified = []
        if verify_evaluation is None:
            reasons.append("evaluation_verifier_required")
        elif not reasons:
            expected = {k: task[k] for k in TASK_FIELDS}
            qualification_binding = task.get("qualification_binding")
            if qualification_binding is not None:
                require(isinstance(qualification_binding, dict) and set(qualification_binding) == {"target_id", "revision", "snapshot"}
                        and all(nonblank(v) for v in qualification_binding.values()), "invalid qualification corpus binding")
                expected.update(qualification_binding)
            expected.update(kind="model_evaluation", profile_digest=digest,
                            required_role="independent_reviewer", implementers=[profile["actor"]])
            for envelope in evaluations:
                try:
                    verified = verify_evaluation(envelope, expected, now)
                    payload, actor = verified["payload"], verified["actor"]
                    require("independent_reviewer" in verified.get("roles", []), "unqualified evaluator role")
                    require(all(payload.get(k) == value for k, value in expected.items() if k not in {"required_role", "implementers"}), "wrong qualification binding")
                    require(nonblank(actor) and actor != profile["actor"] and actor != payload.get("runner_actor")
                            and payload.get("evaluator_actor") == actor, "self or mismatched evaluation")
                    require(payload.get("runner_actor") == profile["actor"], "evaluation runner mismatch")
                    require(nonblank(payload.get("evidence_ref")), "evaluation evidence required")
                    require(type(payload.get("sample_count")) is int and payload["sample_count"] >= min_samples, "insufficient samples")
                    require(instant(payload["issued_at"]) <= clock < instant(payload["expires_at"]), "stale evaluation")
                    if "max_evaluation_age_s" in task:
                        require((clock - instant(payload["issued_at"])).total_seconds() <= number(task["max_evaluation_age_s"], "maximum evaluation age"), "old evaluation")
                    metrics = payload["metrics"]
                    require(metrics["cost_unit"] == cost_unit, "different cost unit")
                    acceptance = number(metrics["independent_acceptance_rate"], "acceptance", 0, 1)
                    violations = number(metrics["contract_violation_rate"], "violations", 0, 1)
                    tool_failures = number(metrics["tool_failure_rate"], "tool failures", 0, 1)
                    cost = number(metrics["cost_per_accepted_task"], "cost")
                    latency = number(metrics["p95_end_to_end_s"], "latency") + queue_s
                    qualified.append({"evaluation_id": payload["id"], "evidence_ref": payload["evidence_ref"],
                                      "cost": cost, "latency_s": latency, "score": cost + latency * time_value,
                                      "eligible": acceptance > 0 and acceptance >= minimum_acceptance
                                      and violations <= maximum_violations and tool_failures <= maximum_tool_failures
                                      and cost <= budget and latency <= deadline,
                                      "issued_at": payload["issued_at"], "expires_at": payload["expires_at"]})
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
            qualified.sort(key=lambda x: (instant(x["issued_at"]), x["evaluation_id"]), reverse=True)
            if not qualified or not qualified[0]["eligible"]:
                reasons.append("no_current_independent_qualification")
        if reasons:
            rejected.append({"profile_id": identifier, "reasons": reasons})
        else:
            # The latest evaluation is authoritative for this exact suite; old
            # optimistic results must not override a newer evaluation.
            best = qualified[0]
            candidates.append({"profile_id": identifier, "profile_digest": digest, **best})
    candidates.sort(key=lambda x: (x["score"], x["latency_s"], x["profile_id"]))
    return {"status": "selected" if candidates else "unqualified", "execution_kind": "model",
            "selected_profile_id": candidates[0]["profile_id"] if candidates else None,
            "fallback_profile_ids": [c["profile_id"] for c in candidates[1:]],
            "qualified_candidates": candidates, "rejected": rejected,
            "cost_unit": cost_unit, "permission_granted": False,
            "note": "Routing eligibility does not grant tool, data, review or release authority."}


def run_evaluation(profile, suite, runner, oracle, now, expires_at):
    """Run real samples and an independent oracle, returning an unsigned payload.

    runner(profile, request)->provider observation; oracle(case, observation)->
    {accepted: bool, contract_violation: bool}. Oracle identity must be separately
    controlled by the caller. Signing this payload is a separate authority action.
    """
    digest = profile_digest(profile)
    require(isinstance(suite, dict) and all(nonblank(suite.get(k)) for k in TASK_FIELDS), "evaluation suite binding required")
    require(nonblank(suite.get("id")) and nonblank(suite.get("evaluator_actor"))
            and suite["evaluator_actor"] != profile["actor"], "independent evaluator required")
    require(instant(expires_at) > instant(now), "evaluation expiry must be in the future")
    cases = suite.get("cases")
    require(isinstance(cases, list) and cases, "evaluation cases required")
    identifiers = [case.get("id") for case in cases]
    require(all(nonblank(x) for x in identifiers) and len(identifiers) == len(set(identifiers)), "duplicate or missing case ID")
    rows = []
    for case in cases:
        started = time.monotonic()
        observation = runner(profile, case["request"])
        verdict = oracle(case, observation)
        require(type(verdict.get("accepted")) is bool and type(verdict.get("contract_violation")) is bool, "oracle verdict must be explicit")
        accepted = observation.get("status") == "ok" and verdict["accepted"] and not verdict["contract_violation"]
        cost = number(observation.get("cost"), "observed evaluation cost (explicit estimate required)")
        require(observation.get("cost_unit", "USD") == suite.get("cost_unit", "USD"), "evaluation cost units differ")
        rows.append({"id": case["id"], "accepted": accepted, "contract_violation": verdict["contract_violation"],
                     "tool_failure": observation.get("status") != "ok", "duration_s": time.monotonic() - started,
                     "cost": cost, "observation_digest": hashlib.sha256(canonical(observation)).hexdigest()})
    accepted = sum(row["accepted"] for row in rows)
    durations = sorted(row["duration_s"] for row in rows)
    total_cost = sum(row["cost"] for row in rows)
    # No acceptance cannot become qualified: acceptance rate is zero and cost is
    # total attempted cost; qualification always requires a nonzero acceptance.
    metrics = {"independent_acceptance_rate": accepted / len(rows),
               "first_pass_acceptance_rate": accepted / len(rows),
               "contract_violation_rate": sum(r["contract_violation"] for r in rows) / len(rows),
               "tool_failure_rate": sum(r["tool_failure"] for r in rows) / len(rows),
               "p50_end_to_end_s": statistics.median(durations),
               "p95_end_to_end_s": durations[max(0, math.ceil(len(rows) * .95) - 1)],
               "cost_per_accepted_task": total_cost / accepted if accepted else total_cost,
               "cost_unit": suite.get("cost_unit", "USD")}
    payload = {k: suite[k] for k in TASK_FIELDS}
    payload.update(schema_version=1, kind="model_evaluation", id=suite["id"],
                   profile_digest=digest, runner_actor=profile["actor"], evaluator_actor=suite["evaluator_actor"],
                   issued_at=now, expires_at=expires_at, sample_count=len(rows), metrics=metrics, samples=rows,
                   evidence_ref="sha256:" + hashlib.sha256(canonical(rows)).hexdigest())
    return payload
