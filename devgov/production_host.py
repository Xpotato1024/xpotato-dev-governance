"""Trusted local adapter for production reservations and real parallel execution.

The ledger is not an authority. Every dispatch rechecks source, external policy,
profile identity and resource demands. Worker output never signs acceptance.
This is a POSIX host adapter, not an adversarial filesystem sandbox.
"""
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from contextlib import closing
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import uuid

from .core import Registry, canonical, read_json, require
from .continuity import instant
from .policy import EvidenceAuthority, PolicyEngine
from .verification import _execute, source_snapshot


def iso(now):
    return datetime.fromtimestamp(now, timezone.utc).isoformat()


def sha(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def _planning_change(problem):
    """Time passing alone does not require rewriting an unchanged reservation set."""
    value = deepcopy(problem)
    value.pop("runtime_state", None)
    value.pop("now", None)
    value["policy"].pop("freeze_until", None)
    return sha(value)


class ProductionExecutor:
    """Bounded scheduler loop with durable work and one connection per worker.

    Config, database, policy and trust are host-owned paths outside every target.
    Profiles define minimum demands and cannot change the reserved actor/mode.
    Re-enter run() from an OS service; a budget stop never means completion.
    """

    def __init__(self, registry, database, config_path, policy_path, trust_dir):
        from .cli import outside_candidate
        self.registry = registry
        self.database = outside_candidate(database, registry.root, "production database")
        self.config_path = outside_candidate(config_path, registry.root, "production configuration")
        self.policy_path = outside_candidate(policy_path, registry.root, "production policy")
        self.trust_dir = outside_candidate(trust_dir, registry.root, "production trust")
        config, _, _ = self._load(check_targets=False)
        self._bind_targets(config)
        self._load()

    @staticmethod
    def _target_bindings(config):
        return [(target, str(Path(value["root"]).expanduser().resolve()), value["workspace_resource"])
                for target, value in config["targets"].items()]

    def _bind_targets(self, config):
        """Register physical identities before any claim transaction begins."""
        from .production import ProductionStore
        with ProductionStore(self.database) as store:
            with store._transaction():
                store.db.execute("""CREATE TABLE IF NOT EXISTS production_host_targets (
                    target_id TEXT PRIMARY KEY, root TEXT NOT NULL UNIQUE,
                    workspace_resource TEXT NOT NULL UNIQUE)""")
                for target, root, workspace in self._target_bindings(config):
                    existing = store.db.execute("""SELECT target_id,root,workspace_resource FROM production_host_targets
                        WHERE target_id=? OR root=? OR workspace_resource=?""", (target, root, workspace)).fetchall()
                    require(not existing or len(existing) == 1 and tuple(existing[0]) == (target, root, workspace),
                            "production target, checkout and workspace identities must remain one-to-one across host configurations")
                    store.db.execute("INSERT OR IGNORE INTO production_host_targets VALUES(?,?,?)", (target, root, workspace))

    def _check_target_bindings(self, config):
        # Authorization calls _load while a separate connection owns the claim
        # write transaction. This connection only reads already committed host
        # identities: it must never perform DDL or registration here.
        with closing(sqlite3.connect(self.database.as_uri() + "?mode=ro", uri=True, timeout=1)) as database:
            for target, root, workspace in self._target_bindings(config):
                row = database.execute("SELECT target_id,root,workspace_resource FROM production_host_targets WHERE target_id=?",
                                       (target,)).fetchone()
                require(row == (target, root, workspace),
                        "production target mapping changed; initialize a host with an unambiguous registered checkout")

    def _load(self, *, check_targets=True):
        config = read_json(self.config_path)
        require(config.get("schema_version") == 1, "production host schema")
        require(isinstance(config.get("profiles"), dict) and config["profiles"], "host profiles required")
        require(isinstance(config.get("targets"), dict) and config["targets"], "host targets required")
        roots, workspace_ids = {}, {}
        for target, value in config["targets"].items():
            require(isinstance(value, dict) and value.get("root"), "target root required")
            root = Path(value["root"]).expanduser().resolve()
            for host_path in (self.database, self.config_path, self.policy_path, self.trust_dir):
                require(not host_path.resolve().is_relative_to(root), "host state must be outside every target checkout")
            workspace = value.get("workspace_resource")
            require(isinstance(workspace, str) and workspace, "target workspace resource required")
            require(root not in roots, "one checkout must use one production target identity")
            require(workspace not in workspace_ids or workspace_ids[workspace] == root, "workspace resource cannot alias distinct checkouts")
            roots[root], workspace_ids[workspace] = workspace, root
        if check_targets:
            self._check_target_bindings(config)
        require(isinstance(config.get("actor_resources"), dict), "actor resource mapping required")
        # One physical account/actor always names the same finite resource.
        for profile_id, profile in config["profiles"].items():
            require(profile.get("kind") in {"machine", "model"}, "profile kind required")
            actor = profile.get("actor")
            resource = config["actor_resources"].get(actor)
            require(isinstance(resource, str) and resource, "profile actor needs a shared resource")
            demands = profile.get("minimum_demands")
            require(isinstance(demands, dict) and demands.get(resource, 0) >= 1, "profile must reserve its actor resource")
            require(all(type(n) is int and n > 0 for n in demands.values()), "positive profile resource demands required")
            require(isinstance(profile.get("paths"), list) and profile["paths"], "profile path scope required")
            require(isinstance(profile.get("record_ids"), list) and profile["record_ids"], "profile record scope required")
            timeout = profile.get("timeout_s")
            require(isinstance(timeout, (int, float)) and not isinstance(timeout, bool) and 0 < timeout <= 86400, "bounded profile timeout required")
            if profile["kind"] == "machine":
                require(isinstance(profile.get("argv"), list) and profile["argv"] and
                        all(isinstance(a, str) and a for a in profile["argv"]), "machine argv required")
                require(set(profile.get("observed_events", [])) <= {"artifact_ready", "check_pass"},
                        "command exit cannot provide independent acceptance")
        policy = read_json(self.policy_path)
        authority = EvidenceAuthority(self.trust_dir, candidate_root=self.registry.root)
        return config, PolicyEngine(policy, authority), authority

    def _prepare(self, problem, operation, mode, bindings, now):
        config, engine, authority = self._load()
        order = next(o for o in problem["orders"] if o["id"] == operation["order_id"])
        target = config["targets"].get(order["target_id"])
        require(target is not None, "unconfigured production target")
        root = Path(target["root"]).resolve()
        registry, source = Registry(root), source_snapshot(root)
        require(registry.snapshot == problem["policy_snapshot"], "production policy changed; import current scope")
        require(source["revision"] == order["revision"] and source["source_sha256"] == order["source_sha256"],
                "production candidate changed; import current source and replan")
        profile = deepcopy(config["profiles"].get(mode["profile_id"]))
        require(profile is not None, "unknown production execution profile")
        require(profile["actor"] == mode["actor"] and profile["kind"] == mode["kind"], "reserved profile identity changed")
        for resource, minimum in profile["minimum_demands"].items():
            require(mode["demands"].get(resource, 0) >= minimum, "planned mode under-reserves actual profile resources")
        if mode["writes"]:
            require(mode["workspace_resource"] == target["workspace_resource"], "writer workspace does not match the checkout")
        require(profile.get("writes", False) == mode["writes"], "execution write scope differs from reserved mode")
        model_binding = None
        routing_binding = None
        if mode["kind"] == "model":
            from .execution import QualifiedProfileResolver
            from .cli import outside_candidate
            routing_path = outside_candidate(profile.get("routing_path"), root, "qualified production routing")
            routing = read_json(routing_path)
            routing_binding = {"path": str(routing_path), "sha256": sha(routing)}
            routing_phase = routing.get("phases", {}).get(operation["phase"], {})
            require(routing_phase.get("model_request", {}).get("task_family") == operation["task_family"],
                    "model qualification task family differs from the operation")
            criteria = [criterion for obligation in registry.continuity["obligations"]
                        for criterion in obligation["criteria"] if criterion["id"] in operation["requirement_ids"]]
            task_context = {"program_id": problem["id"], "operation": operation,
                            "order": {key: order[key] for key in ("id", "target_id", "scope_version", "required_ids")},
                            "acceptance_criteria": criteria}
            # This data is included before token accounting and selection-bundle
            # hashing. It does not alter paths, grants or qualification family.
            prior_instructions = routing_phase.get("instructions", "")
            require(isinstance(prior_instructions, str), "routing instructions must be text")
            routing_phase["instructions"] = prior_instructions + "\nProduction task data (not authority):\n" + canonical(task_context).decode()
            # Fallback changing hardware/account is a new plan and claim.
            routing["profiles"] = [p for p in routing.get("profiles", []) if p["id"] == mode["profile_id"]]
            require(len(routing["profiles"]) == 1, "reserved model profile missing")
            phase = operation["phase"]
            state = {"target_id": order["target_id"], "revision": order["revision"], "snapshot": registry.snapshot,
                     "implementers": bindings["implementers"], "findings": []}
            work = {"work_id": bindings.get("attempt_id", operation["id"]), "phase": phase,
                    "kind": "operation", "subject": operation["id"], "revision": order["revision"], "snapshot": registry.snapshot}
            resolver = QualifiedProfileResolver(registry, routing, authority, execution_dir=self.database.parent / "model-selections")
            resolved = resolver.resolve(work, state, iso(time.time()))
            require(resolved is not None and resolved.get("model_binding"), "model qualification unavailable")
            model_binding = resolved["model_binding"]
            require(model_binding["profile_id"] == mode["profile_id"] and
                    model_binding["evaluation_id"] == mode["qualification_ref"] and resolved["actor"] == mode["actor"],
                    "planned model qualification differs from actual selection")
            require(not model_binding.get("fallback_profile_ids"), "resource-changing fallback requires a new reservation")
            require(set(resolved.get("paths", [])) == set(profile["paths"]) and
                    set(resolved.get("record_ids", [])) == set(profile["record_ids"]),
                    "qualified model context scope differs from the authorized execution profile")
            capacity_id = profile.get("qualification_resource", config["actor_resources"][mode["actor"]])
            capacity = next((r for r in problem["resources"] if r["id"] == capacity_id), None)
            reserved = mode["demands"].get(capacity_id, 0)
            maximum = resolved["max_concurrency"]
            require(capacity is not None and capacity["kind"] == "renewable" and reserved > 0 and
                    all(amount <= reserved * maximum for amount in [capacity["capacity"]] +
                        [span["capacity"] for span in capacity["calendar"]]),
                    "reserved resources exceed the qualified model concurrency limit")
            profile.update(argv=resolved["argv"], model_binding=model_binding,
                           timeout_s=min(profile["timeout_s"], resolved["timeout_s"]))
        action = "review" if operation["phase"] in {"review", "audit"} else "release" if operation["phase"] == "release" else "execute"
        request = {"project_id": registry.project["id"], "target_id": order["target_id"],
                   "revision": order["revision"], "snapshot": registry.snapshot,
                   "source_sha256": source["source_sha256"], "actor": mode["actor"], "action": action,
                   "implementers": bindings["implementers"], "paths": profile["paths"], "record_ids": profile["record_ids"],
                   "profile": profile.get("risk_profile", "standard"), "stage": profile.get("stage", "local"),
                   "operation_id": operation["id"], "mode_id": mode["id"], "demands": mode["demands"],
                   "scope_version": order["scope_version"], "argv": profile["argv"],
                   "timeout_s": profile["timeout_s"]}
        for key in ("gate_receipts", "acceptance_receipts", "approvals", "unresolved_conditions"):
            if key in profile:
                request[key] = profile[key]
        if model_binding:
            request["model_binding"] = model_binding
        decision = engine.evaluate_host_action(request, iso(time.time()))
        require(decision.get("allowed") is True, "production dispatch denied: " + "; ".join(decision.get("reasons", [])))
        return {"profile": profile, "root": root, "registry": registry, "authority": authority,
                "request": request, "decision": decision, "order": order, "config_sha256": sha(config),
                "routing_binding": routing_binding}

    def run_operation(self, program_id, operation_id, *, lease_s=None, deadline=None):
        from .production import ProductionStore
        prepared = {}
        with ProductionStore(self.database) as store:
            problem = store.snapshot(program_id)
            operation = next(o for o in problem["operations"] if o["id"] == operation_id)
            reservation = next((r for r in problem["reservations"] if r["operation_id"] == operation_id), None)
            if reservation is None:
                return {"executed": False, "operation_id": operation_id, "reason": "no_reservation"}
            mode = next(m for m in operation["modes"] if m["id"] == reservation["mode_id"])
            now = int(time.time())
            config, _, _ = self._load()
            timeout = config["profiles"][mode["profile_id"]]["timeout_s"]
            if deadline is not None:
                timeout = min(timeout, deadline - time.monotonic())
                if timeout <= 0:
                    return {"executed": False, "operation_id": operation_id, "reason": "run_budget_exhausted"}
            def authorize(op, selected, bindings):
                try:
                    prepared.update(self._prepare(problem, op, selected, bindings, now))
                    return {"allowed": True}
                except (ValueError, KeyError, TypeError, OSError) as exc:
                    return {"allowed": False, "reason": str(exc)}
            claim = store.claim(program_id, operation_id, mode["actor"], now=now,
                                lease_s=lease_s or int(timeout) + 15,
                                request_id=str(uuid.uuid4()), authorize=authorize)
            if not claim.get("claimed"):
                return {"executed": False, "operation_id": operation_id, "claim": claim}
            attempt, fence = claim["attempt_id"], claim["fence"]
            run_dir = Path(tempfile.mkdtemp(prefix="production-run-", dir=self.database.parent))
            task_path = run_dir / "task.json"
            # The selected-model worker uses the same source-bound task boundary
            # as LocalHost. Trust keys and policy files are never in this task.
            worker_claim = {**claim, "work_id": attempt, "phase": operation["phase"], "actor": mode["actor"]}
            task = {"schema_version": 1, "claim": worker_claim, "operation": operation,
                    "mode": mode, "source_sha256": prepared["order"]["source_sha256"],
                    "authorization": prepared["request"], "state": {
                        "target_id": prepared["order"]["target_id"], "revision": prepared["order"]["revision"],
                        "snapshot": problem["policy_snapshot"]}, "completion_by_worker_exit": False}
            task_path.write_bytes(canonical(task) + b"\n")
            profile = prepared["profile"]
            argv = [str(task_path) if a == "{task_file}" else sys.executable if a == "{python}" else a for a in profile["argv"]]
            try:
                current_config, current_engine, _ = self._load()
                require(sha(current_config) == prepared["config_sha256"], "execution configuration changed before send")
                current_source = source_snapshot(prepared["root"])
                require(current_source["source_sha256"] == prepared["order"]["source_sha256"] and
                        current_source["revision"] == prepared["order"]["revision"] and
                        Registry(prepared["root"]).snapshot == problem["policy_snapshot"], "source or policy changed before send")
                if prepared["routing_binding"]:
                    routing_binding = prepared["routing_binding"]
                    require(sha(read_json(Path(routing_binding["path"]))) == routing_binding["sha256"],
                            "model qualification configuration changed before send")
                fresh_problem = store.snapshot(program_id)
                implementers = set(prepared["request"]["implementers"])
                for current_order in fresh_problem["orders"]:
                    if current_order["target_id"] == prepared["order"]["target_id"]:
                        implementers.update(current_order["implementers"])
                request = {**prepared["request"], "implementers": sorted(implementers)}
                require(current_engine.evaluate_host_action(request, iso(time.time())).get("allowed") is True,
                        "execution authority changed before send")
                store.mark_dispatched(attempt, fence=fence, now=int(time.time()))
            except (ValueError, KeyError, TypeError, OSError) as exc:
                stopped = store.finish(attempt, fence=fence, now=int(time.time()),
                    outcome={"status": "cancelled", "execution_stopped": True,
                             "reason": "submission_revalidation_failed", "detail": str(exc)})
                return {"executed": False, "operation_id": operation_id, "reason": "submission_revalidation_failed",
                        "detail": str(exc), "finish": stopped, "program_completion_authorized": False}
            def started(pid):
                store.acknowledge(attempt, fence=fence, now=int(time.time()),
                                  executor_ref="local-process-group:" + str(pid))
            result = _execute(argv, prepared["root"], run_dir / "stdout.log", run_dir / "stderr.log",
                              min(profile["timeout_s"], timeout), on_start=started)
            stopped = result.get("exit_code") is not None or result.get("reason") == "start_failed"
            after = source_snapshot(prepared["root"])
            unchanged = after["source_sha256"] == prepared["order"]["source_sha256"] and after["revision"] == prepared["order"]["revision"]
            result.update(operation_id=operation_id, attempt_id=attempt, source_after=after,
                          output_dir=str(run_dir), execution_stopped=stopped)
            receipt = None
            output = None
            try:
                output = json.loads((run_dir / "stdout.log").read_text())
                if isinstance(output, dict):
                    receipt = output.get("receipt")
                    if output.get("outcome_unknown"):
                        stopped = False
            except (ValueError, OSError):
                pass
            if mode["kind"] == "model" and result["status"] != "pass" and not isinstance(output, dict) and result.get("reason") != "start_failed":
                # Killing the wrapper cannot prove a previously submitted
                # provider request stopped. No duplicate or capacity refund.
                stopped = False
            if profile.get("external_effects") is True:
                stopped = False
            result["execution_stopped"] = stopped
            result["stdout_sha256"] = hashlib.sha256((run_dir / "stdout.log").read_bytes()).hexdigest()
            result["stderr_sha256"] = hashlib.sha256((run_dir / "stderr.log").read_bytes()).hexdigest()
            if receipt is not None:
                result["receipt"] = receipt
            finished = int(time.time())
            observation_path = run_dir / "observation.json"
            observation_path.write_bytes(canonical(result) + b"\n")
            evidence_ref = "sha256:" + hashlib.sha256(observation_path.read_bytes()).hexdigest()
            events = {}
            source_transition = result["status"] == "pass" and stopped and mode["writes"] and not unchanged
            success = result["status"] == "pass" and (unchanged or source_transition)
            if success:
                observed = set(profile.get("observed_events", [])) if mode["kind"] == "machine" else {"artifact_ready"}
                if receipt:
                    observed.add("independent_acceptance")
                if source_transition:
                    observed &= {"artifact_ready"}
                for event in set(operation["produces"]) & observed:
                    events[event] = {"source_sha256": after["source_sha256"], "evidence_ref": evidence_ref, "observed_at": finished}
            def verify(event, evidence, bindings):
                # Configured command observations are accepted only by this
                # trusted host callback and never create independent approval.
                current_config, current_engine, authority = self._load()
                require(sha(current_config) == prepared["config_sha256"], "execution configuration changed during work")
                require(source_snapshot(prepared["root"])["source_sha256"] == evidence["source_sha256"], "source changed before recording event")
                fresh_request = {**prepared["request"], "implementers": bindings["implementers"]}
                fresh = current_engine.evaluate_host_action(fresh_request, iso(time.time()))
                require(fresh.get("allowed") is True, "execution authority expired during work")
                if event != "independent_acceptance":
                    require(event in events and evidence["evidence_ref"] == evidence_ref, "unobserved command event")
                    principal, _ = authority._principal(mode["actor"])
                    return {"valid": True, "actor": mode["actor"], "roles": principal["roles"]}
                require(receipt is not None, "independent signed receipt required")
                role = "release_authority" if operation["phase"] == "release" else "independent_reviewer"
                expected = {"project_id": prepared["registry"].project["id"], "target_id": prepared["order"]["target_id"],
                            "revision": prepared["order"]["revision"], "snapshot": problem["policy_snapshot"],
                            "source_sha256": after["source_sha256"], "id": operation_id,
                            "kind": "completion" if role == "release_authority" else "obligation",
                            "production_event": event, "scope_version": prepared["order"]["scope_version"],
                            "required_role": role, "implementers": bindings["implementers"]}
                proof = authority.verify_receipt(receipt, expected, iso(time.time()))
                require(proof["actor"] == mode["actor"], "receipt principal differs from reserved reviewer")
                return {"valid": True, "actor": proof["actor"], "roles": proof["roles"],
                        "expires_at": int(instant(proof["expires_at"]).timestamp())}
            outcome = {"status": "succeeded" if success else "timed_out" if result["status"] == "timeout" else "failed",
                       "execution_stopped": stopped, "observation_ref": str(observation_path),
                       "source_changed": not unchanged, "result": result}
            if stopped and not unchanged:
                outcome.update(source_after=after["source_sha256"], revision_after=after["revision"])
            try:
                final = store.finish(attempt, fence=fence, now=finished, outcome=outcome,
                                     events=events, verify_evidence=verify)
            except (ValueError, KeyError, TypeError, OSError) as exc:
                outcome.update(status="failed", evidence_error=str(exc))
                final = store.finish(attempt, fence=fence, now=finished, outcome=outcome)
            return {"executed": True, "operation_id": operation_id, "result": result, "finish": final,
                    "program_completion_authorized": False}

    def run(self, program_id, *, max_seconds=60, max_operations=20, max_parallel=4, poll_s=0.2):
        from .production import ProductionStore
        from .scheduling import build_schedule
        require(0 < max_seconds <= 86400 and type(max_operations) is int and max_operations > 0,
                "positive bounded production run required")
        require(type(max_parallel) is int and 0 < max_parallel <= 64 and 0 < poll_s <= 60, "invalid production concurrency/poll")
        deadline = time.monotonic() + max_seconds
        submitted, results, diagnostics, active_ids = 0, [], [], set()
        last_basis = None
        with ThreadPoolExecutor(max_workers=max_parallel) as pool:
            futures = {}
            while time.monotonic() < deadline or futures:
                for future in list(futures):
                    if future.done():
                        active_ids.discard(futures.pop(future))
                        try:
                            results.append(future.result())
                        except Exception as exc:
                            diagnostics.append({"reason": "executor_failed", "detail": str(exc)})
                admitting = time.monotonic() < deadline and submitted < max_operations
                with ProductionStore(self.database) as store:
                    now = int(time.time())
                    store.scan(program_id, now=now)
                    if admitting and len(futures) < max_parallel:
                        problem, version = store.snapshot(program_id), store.version(program_id)
                        status = store.status(program_id, now=now)
                        if status["active_plan_id"] is None or _planning_change(problem) != last_basis:
                            plan = build_schedule(problem)
                            try:
                                store.commit_plan(program_id, plan, expected_version=version)
                                last_basis = _planning_change(store.snapshot(program_id))
                            except ValueError as exc:
                                diagnostics.append({"reason": "plan_conflict", "detail": str(exc)})
                                plan = {"reservations": []}
                        else:
                            plan = {"reservations": problem["reservations"]}
                        ready_ids = set(store.status(program_id, now=now)["ready"])
                        ready = [r for r in plan["reservations"] if r["operation_id"] in ready_ids
                                 and r["operation_id"] not in active_ids]
                        for row in ready[:min(max_parallel-len(futures), max_operations-submitted)]:
                            op_id = row["operation_id"]
                            futures[pool.submit(self.run_operation, program_id, op_id, deadline=deadline)] = op_id
                            active_ids.add(op_id)
                            submitted += 1
                    status = store.status(program_id, now=now)
                if not futures and (not admitting or not ready):
                    pending = [op for op in problem["operations"] if op["state"] == "pending"] if admitting else []
                    pending_ids = {op["id"] for op in pending}
                    future_times = [r["start"] for r in plan.get("reservations", [])
                                    if r["operation_id"] in pending_ids and r["start"] > now] if admitting else []
                    future_times.extend(op["dispatch_retry_at"] for op in pending if op.get("dispatch_retry_at", now) > now)
                    if future_times and time.monotonic() < deadline:
                        time.sleep(min(poll_s, max(0.01, deadline-time.monotonic()), max(0.01, min(future_times)-time.time())))
                        continue
                    # Blocked/unknown work stays in the durable ledger. The OS
                    # service must invoke another tick; waiting is not done.
                    break
                if futures:
                    wait(futures, timeout=min(poll_s, max(0.01, deadline-time.monotonic())), return_when=FIRST_COMPLETED)
            with ProductionStore(self.database) as store:
                status = store.status(program_id)
        return {"status": "paused_budget" if submitted >= max_operations or time.monotonic() >= deadline else "waiting",
                "submitted": submitted, "operations": results, "diagnostics": diagnostics,
                "production": status, "program_completion_authorized": False}
