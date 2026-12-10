"""CLI for pure planning and explicit trusted production-host operations."""
from pathlib import Path
import time

from .core import canonical, require


REPORTS = ("snapshot", "status", "health", "events", "attempts", "plans", "basis",
           "forecasts", "commitments", "metrics", "outbox")


def standalone_report(args):
    return (args.action in REPORTS and not args.output and args.database
            and Path(args.database).expanduser().is_absolute())


def _report(database, args):
    import sqlite3
    from .production import ProductionStore
    if args.output:
        out = Path(args.output).expanduser().resolve()
        for suffix in ("", "-wal", "-shm", "-journal"):
            file = Path(str(database) + suffix)
            require(out != file and not (out.exists() and file.exists() and out.samefile(file)),
                    "output would overwrite production ledger")
    try:
        with ProductionStore(database, read_only=True) as store:
            if args.action in {"status", "health"}:
                return getattr(store, args.action)(args.program, now=args.now)
            if args.action == "events":
                return store.events(args.program, after=args.after)
            if args.action == "basis":
                return store.planning_basis(args.program)
            return getattr(store, args.action)(args.program)
    except sqlite3.Error as exc:
        raise ValueError(f"cannot read production ledger: {exc}") from exc


def register(sub):
    parser = sub.add_parser("production", help="finite-capacity schedules, durable reservations and conditional forecasts")
    parser.add_argument("action", choices=["plan", "verify-plan", "forecast", "assess", "import", *REPORTS,
        "scan", "commit-plan", "run", "recover", "record-forecast", "commitment", "accept-order"],
        help="planning, forecast or trusted production-host operation")
    file_help = {
        "input": "operation input JSON; privileged host input must be outside the candidate",
        "plan": "baseline schedule JSON to verify, replay or commit",
        "data": "duration and scenario evidence JSON for forecasts",
        "forecast": "forecast JSON for assessment or recording",
        "output": "write the result as canonical JSON to this file",
        "database": "external SQLite ledger (absolute path for read-only reports outside a project)",
        "program": "production program ID", "order": "order ID within the program",
        "config": "host-controlled execution configuration JSON",
        "policy": "host-controlled action policy JSON", "trust-dir": "external receipt trust directory",
        "attempt": "attempt ID for fenced execution recovery"}
    for name in ("input", "plan", "data", "forecast", "output", "database", "program", "order", "config", "policy", "trust-dir", "attempt"):
        parser.add_argument("--" + name, help=file_help[name])
    parser.add_argument("--expected-version", type=int, help="observed program version for atomic compare-and-swap")
    parser.add_argument("--fence", type=int, help="observed attempt fence; required for recovery")
    parser.add_argument("--now", type=int, help="current time on the program's integer clock")
    parser.add_argument("--due-at", type=int, help="proposed deadline on the same program clock")
    parser.add_argument("--min-probability", type=float, help="explicit required on-time probability, between 0 and 1")
    parser.add_argument("--method", choices=["sgs", "cp-sat"], default="sgs", help="schedule builder (default: sgs; cp-sat requires the optimization extra)")
    parser.add_argument("--solver-seconds", type=float, default=1.0, help="CP-SAT solver time budget (default: 1)")
    parser.add_argument("--simulations", type=int, default=200, help="conditional forecast sample count (default: 200)")
    parser.add_argument("--seed", type=int, default=0, help="forecast random seed for reproducible replay (default: 0)")
    parser.add_argument("--max-seconds", type=float, default=60, help="host invocation time budget in seconds (default: 60)")
    parser.add_argument("--max-operations", type=int, default=20, help="maximum operations started per invocation (default: 20)")
    parser.add_argument("--max-parallel", type=int, default=4, help="host parallelism ceiling within planned capacity (default: 4)")
    parser.add_argument("--after", type=int, default=0, help="return events after this event sequence (default: 0)")


def dispatch(registry, args):
    from .cli import document, outside_candidate, default_database
    from .forecast import forecast_completion, assess_commitment
    from .scheduling import build_schedule
    from .schedule_verify import verify_schedule
    action = args.action
    if action in {"plan", "verify-plan", "forecast", "assess"}:
        problem = document(args.input, "production problem")
        if action == "plan":
            value = build_schedule(problem, method=args.method, max_seconds=args.solver_seconds)
        elif action == "verify-plan":
            value = verify_schedule(problem, document(args.plan, "schedule"))
        elif action == "forecast":
            value = forecast_completion(problem, document(args.data, "forecast data"),
                                        simulations=args.simulations, seed=args.seed, method=args.method,
                                        plan=document(args.plan, "forecast baseline plan") if args.plan else None)
        else:
            require(args.order and args.due_at is not None and args.min_probability is not None,
                    "--order, --due-at and explicit --min-probability risk rule required")
            value = assess_commitment(problem, document(args.plan, "schedule"), document(args.forecast, "forecast"),
                                      args.order, args.due_at, min_probability=args.min_probability)
    else:
        from .production import ProductionStore
        require(args.program or action == "import", "--program required")
        if registry is None:
            require(standalone_report(args), "project required")
            database = Path(args.database).expanduser().resolve()
            if Path("governance/framework.json").is_file():
                database = outside_candidate(database, ".", "production database")
        else:
            path = args.database or default_database(registry.root).with_name("production.sqlite3")
            database = outside_candidate(path, registry.root, "production database")
        if action in REPORTS:
            value = _report(database, args)
        elif action == "run":
            from .production_host import ProductionExecutor
            value = ProductionExecutor(registry, database, args.config, args.policy, args.trust_dir).run(
                args.program, max_seconds=args.max_seconds, max_operations=args.max_operations, max_parallel=args.max_parallel)
        else:
            with ProductionStore(database) as store:
                if action == "import":
                    problem = document(outside_candidate(args.input, registry.root, "trusted production input"))
                    value = store.import_problem(problem, expected_version=args.expected_version)
                elif action == "scan":
                    value = store.scan(args.program, now=args.now)
                elif action == "commit-plan":
                    require(args.expected_version is not None, "--expected-version required for atomic plan commit")
                    value = store.commit_plan(args.program, document(args.plan), expected_version=args.expected_version)
                elif action == "record-forecast":
                    value = store.record_forecast(args.program, document(args.forecast))
                elif action == "recover":
                    # Recovery observations are privileged host facts. A worker
                    # cannot supply 'not executed' to release occupied capacity.
                    require(args.attempt and args.fence is not None, "--attempt and --fence required")
                    observation = document(outside_candidate(args.input, registry.root, "trusted recovery observation"))
                    value = store.recover_execution(args.attempt, fence=args.fence,
                        now=args.now if args.now is not None else int(time.time()), observation=observation)
                else:
                    value = _authorized_record(store, registry, args)
    if args.output:
        output = Path(args.output).expanduser()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(canonical(value) + b"\n")
    code = 0
    if action == "verify-plan" and value.get("valid") is not True:
        code = 1
    if action == "assess" and value.get("supported") is not True:
        code = 1
    if action == "health" and value.get("healthy", value.get("status") == "healthy") is not True:
        code = 1
    return value, code


def _authorized_record(store, registry, args):
    from .cli import document, outside_candidate
    from .policy import EvidenceAuthority, PolicyEngine
    from .production_host import iso
    from .continuity import instant
    authority = EvidenceAuthority(outside_candidate(args.trust_dir, registry.root, "production trust"), candidate_root=registry.root)
    engine = PolicyEngine(document(outside_candidate(args.policy, registry.root, "production policy")), authority)
    proof = document(outside_candidate(args.input, registry.root, "authorized production record"))
    now = args.now if args.now is not None else int(time.time())
    problem = store.snapshot(args.program)
    require(args.order, "--order required")
    order = next(o for o in problem["orders"] if o["id"] == args.order)
    from .core import Registry
    from .verification import source_snapshot
    current = Registry(registry.root)
    source = source_snapshot(registry.root)
    require(current.snapshot == problem["policy_snapshot"], "production policy changed before acceptance or commitment")
    require(source["revision"] == order["revision"] and source["source_sha256"] == order["source_sha256"],
            "production source changed before acceptance or commitment; rebase and reverify")
    expected = {"project_id": registry.project["id"], "target_id": order["target_id"],
                "revision": order["revision"], "snapshot": problem["policy_snapshot"],
                "source_sha256": order["source_sha256"], "scope_version": order["scope_version"]}
    if args.action == "accept-order":
        def verify(event, evidence, bindings):
            require(source_snapshot(registry.root)["source_sha256"] == order["source_sha256"] and
                    Registry(registry.root).snapshot == problem["policy_snapshot"], "source or policy changed during acceptance")
            verified = authority.verify_receipt(proof["envelope"], {**expected, "kind": "completion", "id": args.order,
                "production_event": "order_acceptance", "required_role": "release_authority",
                "implementers": bindings["implementers"]}, iso(args.now if args.now is not None else time.time()))
            request = {**proof["request"], **expected, "actor": verified["actor"], "action": "release",
                       "implementers": bindings["implementers"]}
            decision = engine.evaluate_host_action(request, iso(args.now if args.now is not None else time.time()))
            return {"valid": decision.get("allowed") is True, "actor": verified["actor"], "roles": verified["roles"],
                    "expires_at": int(instant(verified["expires_at"]).timestamp())}
        return store.accept_order(args.program, args.order, now=now, evidence=proof["evidence"], verify_evidence=verify)
    require(args.action == "commitment", "unsupported authorized production record")
    require(proof.get("commitment", {}).get("order_id") == args.order, "commitment order differs from authorized CLI order")
    def authorize(record, bindings):
        require(bindings["order"]["id"] == args.order and record["order_id"] == args.order,
                "commitment authorization target changed")
        require(proof["request"].get("actor") == record["authorizer"], "commitment authorizer mismatch")
        request = {**proof["request"], **expected, "action": "commit_delivery", "production_commitment": record}
        decision = engine.evaluate_host_action(request, iso(args.now if args.now is not None else time.time()))
        return {**decision, "actor": record["authorizer"]}
    return store.record_commitment(args.program, proof["commitment"], now=now, authorize=authorize)
