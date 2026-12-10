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
    init_help = {"project-id": "stable project identifier", "goal": "human-readable goal for this project",
                 "criterion": "observable acceptance criterion for the goal",
                 "check-argv": "JSON array of executable arguments for the project check"}
    for name in ("project-id", "goal", "criterion", "check-argv"):
        init.add_argument("--" + name, required=True, help=init_help[name])
    ctx = sub.add_parser("packet", help="build a revision-bound task context with exact token budget")
    ctx.add_argument("--task", required=True, help="task JSON with current revision, scope and authority")
    ctx.add_argument("--max-tokens", required=True, type=int, help="exact payload token ceiling; overflow blocks instead of truncating")
    ctx.add_argument("--tokenizer", default="tiktoken:cl100k_base", help="tokenizer ID; bundled offline default: tiktoken:cl100k_base")
    ctx.add_argument("--previous", help="previous packet's manifest object saved as JSON, for context comparison")
    chunk = sub.add_parser("chunk", help="retrieve an explicit context reference and verify its digest")
    chunk.add_argument("ref", help="canonical reference to retrieve")
    chunk.add_argument("--sha256", help="expected content SHA-256; reject a mismatch")
    bench = sub.add_parser("benchmark-context", help="measure exact token counts for declared context cases")
    bench.add_argument("--cases", required=True, help="JSON context benchmark cases")
    bench.add_argument("--tokenizer", default="tiktoken:cl100k_base", help="tokenizer ID (default: bundled tiktoken:cl100k_base)")
    contracts = sub.add_parser("contracts", help="validate typed contracts or generate their bindings")
    contracts.add_argument("action", choices=["validate", "generate"], help="validate a schema/instance or generate bindings")
    contracts.add_argument("--contract", required=True, help="typed contract JSON file")
    contracts.add_argument("--instance", help="instance JSON to validate against the contract")
    contracts.add_argument("--output", help="generated bindings directory")
    contracts.add_argument("--check", action="store_true", help="check generated files for drift without rewriting them")
    authority = sub.add_parser("authority", help="manage explicit host evidence identities and signed receipts")
    authority.add_argument("action", choices=["init", "sign", "verify"], help="create a trust store, sign a payload or verify an envelope")
    authority.add_argument("--trust-dir", required=True, help="host-controlled trust directory outside the candidate checkout")
    authority.add_argument("--principals", help="principal definitions JSON for init")
    authority.add_argument("--project-id", help="project identity for init")
    authority.add_argument("--actor", help="configured signing principal for sign")
    authority.add_argument("--payload", help="payload JSON to sign")
    authority.add_argument("--envelope", help="signed envelope JSON to verify")
    authority.add_argument("--binding", help="expected project, source and policy binding JSON")
    authority.add_argument("--ttl", type=int, default=3600, help="receipt validity in seconds (default: 3600)")
    pol = sub.add_parser("policy-check", help="evaluate scoped action authority and mandatory evidence")
    policy_help = {"policy": "host-controlled policy JSON outside the candidate checkout",
                   "request": "action request JSON with complete scope and source binding",
                   "trust-dir": "host-controlled receipt trust directory",
                   "waivers": "JSON array of authenticated waiver envelopes for this action",
                   "debt": "complete durable ledger of active authenticated debt envelopes",
                   "approvals": "JSON array of independent protected-change approval envelopes"}
    for name in ("policy", "request", "trust-dir"):
        pol.add_argument("--" + name, required=True, help=policy_help[name])
    for name in ("waivers", "debt", "approvals"):
        pol.add_argument("--" + name, help=policy_help[name])
    conflicts = sub.add_parser("policy-conflicts", help="check L0 rules statically without granting permission")
    conflicts.add_argument("--policy", required=True, help="host-controlled policy outside the checkout")
    conflicts.add_argument("--trust-dir", help="also validate the authority and named principals against host trust")
    catalog = sub.add_parser("norm-catalog", help="extract proposed principle and documentation entries for host review")
    catalog.add_argument("--stage", action="append", required=True, help="intended stage, repeat to add more")
    norms = sub.add_parser("norms", help="list declared norm coverage without accepting evidence or granting authority")
    norms.add_argument("--policy", required=True, help="host-controlled policy JSON outside the candidate checkout")
    norms.add_argument("--check-framework", action="store_true", help="require a catalog matching the current principles and documentation text")
    models = sub.add_parser("models", help="qualify, probe and execute explicitly configured model profiles")
    models.add_argument("action", choices=["select", "probe", "run", "evaluate"], help="profile selection, availability probe, execution or evaluation")
    model_help = {"input": "selection input JSON with task, profiles, evaluations and availability",
                  "profile": "selected execution profile JSON", "request": "model request JSON",
                  "suite": "evaluation suite JSON with independently defined expected outputs",
                  "trust-dir": "external trust directory for qualification receipts"}
    for name in ("input", "profile", "request", "suite", "trust-dir"):
        models.add_argument("--" + name, help=model_help[name])
    host = sub.add_parser("host", help="operate durable targets, fenced claims and authenticated acceptance")
    host.add_argument("action", choices=["init", "sync", "status", "observations", "health", "events",
                                           "rebase", "claim", "heartbeat", "finish", "ingest", "finding", "run", "watch"], help="host operation; run and watch obey explicit step/time bounds")
    host.add_argument("--target", default="product", help="durable target ID (default: product)")
    host.add_argument("--database", help="external SQLite state database (default: XDG state directory)")
    host.add_argument("--trust-dir", help="external receipt trust directory")
    host.add_argument("--revision", help="candidate revision for initialization or rebase")
    host.add_argument("--implementer", action="append", default=[], help="known implementation principal; repeat to register all implementers")
    host.add_argument("--actor", default="runner", help="configured action principal (default: runner)")
    host.add_argument("--input", help="operation-specific JSON input; privileged observations must be host-controlled")
    host.add_argument("--claim", help="fenced claim JSON returned by the host")
    host.add_argument("--profiles", help="host-controlled phase execution profiles JSON")
    host.add_argument("--routing", help="host-controlled qualified model routing configuration")
    host.add_argument("--as-of", help="evaluation time as an ISO 8601 timestamp")
    host.add_argument("--lease-seconds", type=int, default=60, help="claim lease duration (default: 60)")
    host.add_argument("--max-steps", type=int, default=20, help="maximum host operations per invocation (default: 20)")
    host.add_argument("--max-seconds", type=float, default=300, help="execution time budget in seconds (default: 300)")
    host.add_argument("--poll-seconds", type=float, default=1, help="watch polling interval in seconds (default: 1)")
    host.add_argument("--after", type=int, default=0, help="return events after this event sequence (default: 0)")
    host.add_argument("--policy", help="host-controlled action and evidence policy JSON")
    mcp = sub.add_parser("mcp", help="serve MCP stdio at the fixed project root")
    mcp.add_argument("--allow-execution", action="store_true", help="explicitly enable execution-capable MCP tools")
    mcp.add_argument("--database", help="external host SQLite state database")
    mcp.add_argument("--production-database", help="external production SQLite state database")
    mcp.add_argument("--trust-dir", help="host-controlled receipt trust directory")
    mcp.add_argument("--policy", help="external policy for host evidence and deferral evaluation")
    return {"init", "packet", "chunk", "benchmark-context", "contracts", "authority", "policy-check", "policy-conflicts", "norm-catalog", "norms", "models", "host", "mcp", "production"}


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
    elif cmd == "policy-conflicts":
        from .l0 import analyze_l0
        from .policy import EvidenceAuthority
        policy = document(outside_candidate(args.policy, registry.root, "trusted policy"))
        require(isinstance(policy, dict), "policy must be a JSON object")
        principals = EvidenceAuthority(args.trust_dir, candidate_root=registry.root).config if args.trust_dir else None
        if principals is not None:
            require(principals["project_id"] == policy["project_id"], "foreign L0 trust store")
        value = analyze_l0(policy, principals["principals"] if principals is not None else None)
        checked = principals is not None and "l0" in policy
        value["principal_check"] = "performed" if checked else "not_performed"
        value["diagnostic"] = {
            "pass": "l0_static_pass_checked" if checked else "l0_static_pass_unchecked",
            "not_configured": "l0_not_configured",
            "blocked": "l0_conflict",
        }[value["status"]]
        return value, 0 if value["status"] == "pass" else 1
    elif cmd == "norm-catalog":
        from .norm_coverage import framework_norm_catalog
        value = {"norm_catalog": framework_norm_catalog(registry.framework, args.stage),
                 "permission_granted": False, "program_completion_authorized": False}
    elif cmd == "norms":
        from .norms import norm_inventory
        policy = document(outside_candidate(args.policy, registry.root, "trusted policy"))
        value = norm_inventory(policy)
        value["program_completion_authorized"] = False
        value["permission_granted"] = False
        if args.check_framework:
            from .norm_coverage import compare_framework_catalog
            value["framework_comparison"] = compare_framework_catalog(policy, registry.framework)
            if value["framework_comparison"]["status"] != "pass":
                return value, 1
        if value["coverage"]["status"] == "blocked":
            return value, 1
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
        engine, trusted_policy = None, None
        if args.policy:
            require(authority is not None, "trusted policy requires --trust-dir")
            trusted_policy = document(outside_candidate(args.policy, registry.root, "trusted policy"))
            engine = PolicyEngine(trusted_policy, authority)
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
                       completion_contexts=trusted_policy.get("completion_contexts") if trusted_policy else None,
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
