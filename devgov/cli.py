"""Application adapters for XDG; authority files are explicit host inputs."""
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import subprocess

from .core import canonical, read_json, require


def register(sub):
    from .production_cli import register as register_production
    register_production(sub)
    init = sub.add_parser("init", help="initialize explicit project scope without overwriting governance")
    for name in ("project-id", "goal", "criterion", "check-argv"):
        init.add_argument("--" + name, required=True)
    ctx = sub.add_parser("packet", help="build a revision-bound task context with exact token budget")
    ctx.add_argument("--task", required=True)
    ctx.add_argument("--max-tokens", required=True, type=int)
    ctx.add_argument("--tokenizer", default="tiktoken:cl100k_base")
    ctx.add_argument("--previous")
    chunk = sub.add_parser("chunk")
    chunk.add_argument("ref")
    chunk.add_argument("--sha256")
    bench = sub.add_parser("benchmark-context")
    bench.add_argument("--cases", required=True)
    bench.add_argument("--tokenizer", default="tiktoken:cl100k_base")
    contracts = sub.add_parser("contracts")
    contracts.add_argument("action", choices=["validate", "generate"])
    contracts.add_argument("--contract", required=True)
    contracts.add_argument("--instance")
    contracts.add_argument("--output")
    contracts.add_argument("--check", action="store_true")
    authority = sub.add_parser("authority")
    authority.add_argument("action", choices=["init", "sign", "verify"])
    authority.add_argument("--trust-dir", required=True)
    authority.add_argument("--principals")
    authority.add_argument("--project-id")
    authority.add_argument("--actor")
    authority.add_argument("--payload")
    authority.add_argument("--envelope")
    authority.add_argument("--binding")
    authority.add_argument("--ttl", type=int, default=3600)
    pol = sub.add_parser("policy-check")
    for name in ("policy", "request", "trust-dir"):
        pol.add_argument("--" + name, required=True)
    for name in ("waivers", "debt", "approvals"):
        pol.add_argument("--" + name)
    models = sub.add_parser("models")
    models.add_argument("action", choices=["select", "probe", "run", "evaluate"])
    for name in ("input", "profile", "request", "suite", "trust-dir"):
        models.add_argument("--" + name)
    host = sub.add_parser("host")
    host.add_argument("action", choices=["init", "sync", "status", "observations", "health", "events",
                                           "rebase", "claim", "heartbeat", "finish", "ingest", "finding", "run", "watch"])
    host.add_argument("--target", default="product")
    host.add_argument("--database")
    host.add_argument("--trust-dir")
    host.add_argument("--revision")
    host.add_argument("--implementer", action="append", default=[])
    host.add_argument("--actor", default="runner")
    host.add_argument("--input")
    host.add_argument("--claim")
    host.add_argument("--profiles")
    host.add_argument("--routing", help="host-controlled qualified model routing configuration")
    host.add_argument("--as-of")
    host.add_argument("--lease-seconds", type=int, default=60)
    host.add_argument("--max-steps", type=int, default=20)
    host.add_argument("--max-seconds", type=float, default=300)
    host.add_argument("--poll-seconds", type=float, default=1)
    host.add_argument("--after", type=int, default=0)
    host.add_argument("--policy")
    mcp = sub.add_parser("mcp", help="serve MCP stdio at the fixed project root")
    mcp.add_argument("--allow-execution", action="store_true")
    mcp.add_argument("--database")
    mcp.add_argument("--production-database")
    mcp.add_argument("--trust-dir")
    mcp.add_argument("--policy", help="external policy for host evidence and deferral evaluation")
    return {"init", "packet", "chunk", "benchmark-context", "contracts", "authority", "policy-check", "models", "host", "mcp", "production"}


def document(path, label="input"):
    require(path, f"{label} file is required")
    return read_json(Path(path))


def outside_candidate(path, root, label):
    require(path, f"{label} path is required")
    value = Path(path).expanduser().resolve()
    require(not value.is_relative_to(Path(root).resolve()), f"{label} must be host-controlled outside the candidate checkout")
    return value


def default_database(root):
    base = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state"))
    key = hashlib.sha256(str(Path(root).resolve()).encode()).hexdigest()[:20]
    return base / "xdg" / key / "state.sqlite3"


def current_revision(root):
    result = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=False)
    require(result.returncode == 0, "commit the candidate or supply --revision")
    return result.stdout.strip()


def dispatch(registry, args):
    cmd = args.cmd
    if cmd == "production":
        from .production_cli import dispatch as production_dispatch
        return production_dispatch(registry, args)
    elif cmd == "packet":
        from .context import build_packet
        value = build_packet(registry, document(args.task), args.max_tokens, args.tokenizer,
                             document(args.previous) if args.previous else None)
    elif cmd == "chunk":
        from .context import retrieve_chunk
        value = retrieve_chunk(registry, args.ref, args.sha256)
    elif cmd == "benchmark-context":
        from .context import benchmark_context
        value = benchmark_context(registry, document(args.cases), args.tokenizer)
    elif cmd == "contracts":
        from .contracts import validate_contract, validate_instance, write_bindings
        contract = document(args.contract)
        if args.action == "validate":
            value = validate_instance(contract, document(args.instance)) if args.instance else {
                "status": "pass", "contract_sha256": validate_contract(contract)}
        else:
            require(args.output, "bindings output directory required")
            value = write_bindings(contract, args.output, args.check)
    elif cmd == "authority":
        from .policy import EvidenceAuthority
        if args.action == "init":
            authority = EvidenceAuthority.create(args.trust_dir, args.project_id, document(args.principals), registry.root)
            value = {"status": "initialized", "project_id": authority.config["project_id"],
                     "principals": {actor: row["roles"] for actor, row in authority.config["principals"].items()}}
        else:
            authority = EvidenceAuthority(args.trust_dir, candidate_root=registry.root)
            value = authority.sign(args.actor, document(args.payload), ttl_s=args.ttl) if args.action == "sign" else authority.verify_receipt(
                document(args.envelope), document(args.binding) if args.binding else {})
    elif cmd == "policy-check":
        from .policy import EvidenceAuthority, PolicyEngine
        authority = EvidenceAuthority(args.trust_dir, candidate_root=registry.root)
        policy = document(outside_candidate(args.policy, registry.root, "trusted policy"))
        value = PolicyEngine(policy, authority).evaluate(document(args.request),
            waivers=document(args.waivers) if args.waivers else [],
            active_debt=document(args.debt) if args.debt else [], approvals=document(args.approvals) if args.approvals else [])
        return value, 0 if value["allowed"] else 1
    elif cmd == "models":
        from .models import choose_profile, run_evaluation
        from .providers import probe_profile, run_profile
        if args.action == "select":
            from .policy import EvidenceAuthority
            authority = EvidenceAuthority(args.trust_dir, candidate_root=registry.root) if args.trust_dir else None
            inputs = document(args.input)
            value = choose_profile(inputs["task"], inputs["profiles"], inputs["evaluations"], inputs["availability"],
                                   datetime.now(timezone.utc).isoformat(), authority.verify_receipt if authority else None)
            return value, 0 if value["status"] in {"selected", "deterministic"} else 1
        profile = document(args.profile)
        if args.action == "probe":
            value = probe_profile(profile)
            return value, 0 if value.get("available") else 1
        if args.action == "run":
            value = run_profile(profile, document(args.request), cwd=registry.root)
        else:
            # A benchmark suite has exact expected outputs owned by the evaluator,
            # not model-provided scores. Semantic evaluation uses the Python API.
            suite = document(args.suite)
            from datetime import timedelta
            now = datetime.now(timezone.utc)
            def runner(selected, request):
                return run_profile(selected, request, cwd=registry.root)
            def oracle(case, observation):
                require(isinstance(case.get("expected_output"), str), "evaluation case requires expected_output")
                return {"accepted": observation.get("text") == case["expected_output"],
                        "contract_violation": False}
            value = run_evaluation(profile, suite, runner, oracle, now.isoformat(), (now + timedelta(days=7)).isoformat())
    elif cmd == "host":
        from .host import LocalHost
        from .policy import EvidenceAuthority, PolicyEngine
        authority = EvidenceAuthority(args.trust_dir, candidate_root=registry.root) if args.trust_dir else None
        db = args.database or default_database(registry.root)
        engine = None
        if args.policy:
            require(authority is not None, "trusted policy requires --trust-dir")
            engine = PolicyEngine(document(outside_candidate(args.policy, registry.root, "trusted policy")), authority)
        resolver, routing = None, None
        if args.routing:
            from .execution import QualifiedProfileResolver
            require(authority is not None, "qualified routing requires --trust-dir")
            require(engine is not None, "qualified routing requires --policy")
            routing_path = outside_candidate(args.routing, registry.root, "routing configuration")
            routing = document(routing_path)
            resolver = QualifiedProfileResolver(registry, routing, authority, config_path=routing_path)
        with LocalHost(registry, db, verify_receipt=authority.verify_receipt if authority else None,
                       authorize_action=engine.evaluate_host_action if engine else None,
                       authorize_deferral=engine.evaluate if engine else None,
                       profile_resolver=resolver,
                       project_id=authority.config["project_id"] if authority else registry.project.get("id", "xdg")) as host:
            action, target, now = args.action, args.target, args.as_of
            if action == "init":
                require(args.implementer, "at least one implementer identity required")
                value = host.initialize(target, args.revision or current_revision(registry.root), args.implementer, now)
            elif action == "rebase":
                value = host.rebase(target, args.revision or current_revision(registry.root), now)
            elif action in {"sync", "status", "health"}:
                value = getattr(host, action)(target, now=now)
            elif action == "observations":
                value = host.observations(target)
            elif action == "events":
                value = host.events(target, after=args.after)
            elif action == "claim":
                scope = document(outside_candidate(args.input, registry.root, "claim scope")) if args.input else None
                value = {"claim": host.claim(target, args.actor, args.lease_seconds, now, scope=scope)}
            elif action == "heartbeat":
                value = host.heartbeat(document(args.claim), args.lease_seconds, now)
            elif action == "finish":
                value = host.finish(document(args.claim), document(args.input), now)
            elif action == "ingest":
                value = host.ingest(target, document(args.input), now)
            elif action == "finding":
                value = host.add_finding(target, document(args.input), args.actor, now)
            else:
                if args.profiles:
                    profiles = document(outside_candidate(args.profiles, registry.root, "execution profiles"))
                else:
                    require(routing is not None, "host execution requires --profiles or --routing")
                    profiles = routing["phases"]
                value = host.run(target, profiles, args.actor, max_steps=args.max_steps,
                                 max_seconds=args.max_seconds, poll_s=args.poll_seconds)
            if action == "health":
                return value, 0 if value.get("healthy", value.get("status") == "healthy") else 1
    else:
        raise ValueError("unknown XDG command")
    return value, 1 if isinstance(value, dict) and value.get("status") in {"failed", "error", "timeout"} else 0
