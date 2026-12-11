"""MCP stdio adapter; fixed roots and read-only tools unless explicitly enabled."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

from jsonschema import Draft202012Validator

from .core import Registry, canonical, installed_version, read_json, require
from .continuity import reconcile


PROTOCOL_VERSION = "2025-06-18"
MAX_MESSAGE_CHARS = 4 * 1024 * 1024


def schema(properties, required=()):
    return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}


def tools(allow_execution=False, has_host=False, has_production=False):
    text = {"type": "string", "minLength": 1}
    array = {"type": "array", "items": text}
    specs = [
        ("xdg_context", "Resolve mandatory scoped governance context", schema({"paths": array, "ids": array, "max_bytes": {"type": "integer", "minimum": 1}})),
        ("xdg_record", "Read a canonical record and its resolved reference", schema({"id": text}, ["id"])),
        ("xdg_plan", "Read the declared mechanical verification plan", schema({"stage": text}, ["stage"])),
        ("xdg_reconcile", "Assess remaining target work without granting authority", schema({"target": text, "revision": text, "state": {"type": "object"}, "as_of": text}, ["target", "revision"])),
        ("xdg_production_plan", "Calculate a finite-capacity schedule without dispatch authority", schema({
            "problem": {"type": "object"}, "method": {"enum": ["sgs", "cp-sat"]},
            "max_seconds": {"type": "number", "exclusiveMinimum": 0, "maximum": 10}}, ["problem"])),
        ("xdg_production_verify", "Independently verify a production schedule", schema({
            "problem": {"type": "object"}, "plan": {"type": "object"}}, ["problem", "plan"])),
        ("xdg_production_forecast", "Simulate a conditional delivery forecast; no commitment authority", schema({
            "problem": {"type": "object"}, "data": {"type": "object"}, "plan": {"type": "object"},
            "simulations": {"type": "integer", "minimum": 1, "maximum": 1000},
            "seed": {"type": "integer"}}, ["problem", "data"])),
    ]
    if has_host:
        specs += [("xdg_host_status", "Read persisted target and queue status", schema({"target": text}, ["target"])),
                  ("xdg_host_health", "Read scheduler and lease health", schema({"target": text}, ["target"]))]
    if has_production:
        specs += [("xdg_production_status", "Read the durable full production ledger status", schema({"program": text}, ["program"])),
                  ("xdg_production_health", "Observe scanner age, uncertain executions and overdue work", schema({"program": text}, ["program"]))]
    if allow_execution:
        specs.append(("xdg_verify", "Execute this configured project's declared stage", schema({"stage": text}, ["stage"])))
        if has_host:
            specs.append(("xdg_ingest", "Validate and ingest a signed independent observation", schema({"target": text, "envelope": {"type": "object"}}, ["target", "envelope"])))
    return [{"name": name, "description": description, "inputSchema": shape,
             "annotations": {"readOnlyHint": name not in {"xdg_verify", "xdg_ingest"},
                             "destructiveHint": False, "openWorldHint": False}}
            for name, description, shape in specs]


class Server:
    def __init__(self, root, allow_execution=False, host=None, *, policy_path=None, policy_sha256=None, production=None):
        self.root = Path(root).resolve()
        self.allow_execution = allow_execution
        self.host = host
        self.production = production
        require((policy_path is None) == (policy_sha256 is None), "policy path and loaded digest must be supplied together")
        self.policy_path = Path(policy_path).expanduser().absolute() if policy_path is not None else None
        self.policy_sha256 = policy_sha256
        self.initialized = False
        self.ready = False
        self.specs = {row["name"]: row for row in tools(allow_execution, host is not None, production is not None)}

    def call(self, name, arguments):
        spec = self.specs.get(name)
        require(spec is not None, "unknown or disabled XDG tool")
        errors = list(Draft202012Validator(spec["inputSchema"]).iter_errors(arguments))
        require(not errors, "invalid tool arguments: " + (errors[0].message if errors else ""))
        reg = Registry(self.root)
        if name in {"xdg_host_status", "xdg_host_health", "xdg_ingest"}:
            require(self.host.registry.snapshot == reg.snapshot,
                    "target policy changed; rebase the target and restart the MCP session")
            if self.policy_path is not None:
                from .cli import outside_candidate
                policy_path = outside_candidate(self.policy_path, self.root, "trusted policy")
                current = hashlib.sha256(canonical(read_json(policy_path))).hexdigest()
                require(current == self.policy_sha256,
                        "trusted policy changed; restart the MCP session to load its current grants")
        if name == "xdg_context":
            return reg.context(arguments.get("paths", []), arguments.get("ids", []), arguments.get("max_bytes"))
        if name == "xdg_record":
            return reg.record(arguments["id"])
        if name == "xdg_plan":
            return reg.plan(arguments["stage"])
        if name == "xdg_reconcile":
            return reconcile(reg, arguments["target"], arguments["revision"],
                             arguments.get("as_of", datetime.now(timezone.utc).isoformat()), arguments.get("state"))
        if name == "xdg_production_plan":
            from .scheduling import build_schedule
            return build_schedule(arguments["problem"], method=arguments.get("method", "sgs"), max_seconds=arguments.get("max_seconds", 1.0))
        if name == "xdg_production_verify":
            from .schedule_verify import verify_schedule
            return verify_schedule(arguments["problem"], arguments["plan"])
        if name == "xdg_production_forecast":
            from .forecast import forecast_completion
            return forecast_completion(arguments["problem"], arguments["data"], simulations=arguments.get("simulations", 200),
                                       seed=arguments.get("seed", 0), plan=arguments.get("plan"))
        if name == "xdg_production_status":
            return self.production.status(arguments["program"])
        if name == "xdg_production_health":
            return self.production.health(arguments["program"])
        if name == "xdg_verify":
            from .verification import run_verification
            return run_verification(reg, arguments["stage"], self.root / ".evidence" / "verification")
        if name == "xdg_host_status":
            return self.host.status(arguments["target"])
        if name == "xdg_host_health":
            return self.host.health(arguments["target"])
        if name == "xdg_ingest":
            return self.host.ingest(arguments["target"], arguments["envelope"])
        raise ValueError("unknown tool")

    def handle(self, message):
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
            return error(None, -32600, "Invalid Request")
        identifier = message.get("id")
        if "id" in message and (isinstance(identifier, bool) or not isinstance(identifier, (int, str))):
            return error(None, -32600, "Invalid request ID")
        method, params = message["method"], message.get("params", {})
        if "id" not in message:
            if method == "notifications/initialized" and self.initialized:
                self.ready = True
            return None
        if method == "ping":
            return result(identifier, {})
        if method == "initialize":
            if self.initialized or not isinstance(params, dict) or not isinstance(params.get("protocolVersion"), str):
                return error(identifier, -32602, "Invalid initialization")
            self.initialized = True
            return result(identifier, {"protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "xdg", "version": installed_version() or "unknown"}})
        if not self.ready:
            return error(identifier, -32002, "Initialize the MCP session first")
        if method == "tools/list":
            return result(identifier, {"tools": list(self.specs.values())})
        if method == "tools/call":
            if not isinstance(params, dict) or params.get("name") not in self.specs:
                return error(identifier, -32602, "Unknown or disabled tool")
            try:
                value = self.call(params["name"], params.get("arguments", {}))
                return result(identifier, {"content": [{"type": "text", "text": canonical(value).decode()}],
                                           "structuredContent": value, "isError": False})
            except (ValueError, KeyError, TypeError, OSError) as exc:
                return result(identifier, {"content": [{"type": "text", "text": str(exc)}], "isError": True})
        return error(identifier, -32601, "Method not found")


def result(identifier, value):
    return {"jsonrpc": "2.0", "id": identifier, "result": value}


def error(identifier, code, message):
    return {"jsonrpc": "2.0", "id": identifier, "error": {"code": code, "message": message}}


def serve(server, input_stream=None, output_stream=None):
    input_stream, output_stream = input_stream or sys.stdin, output_stream or sys.stdout
    while True:
        line = input_stream.readline(MAX_MESSAGE_CHARS + 1)
        if not line:
            return 0
        if len(line) > MAX_MESSAGE_CHARS:
            while line and not line.endswith("\n"):
                line = input_stream.readline(MAX_MESSAGE_CHARS + 1)
            response = error(None, -32700, "Message exceeds limit")
        else:
            try:
                def unique(pairs):
                    value = {}
                    for key, item in pairs:
                        require(key not in value, "duplicate JSON key")
                        value[key] = item
                    return value
                message = json.loads(line, object_pairs_hook=unique,
                                     parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))
                response = server.handle(message)
            except (ValueError, UnicodeError):
                response = error(None, -32700, "Parse error")
        if response is not None:
            output_stream.write(canonical(response).decode() + "\n")
            output_stream.flush()


def _build_parser():
    parser = argparse.ArgumentParser(prog="xdg-mcp")
    parser.add_argument("--root", default=".")
    parser.add_argument("--allow-execution", action="store_true")
    parser.add_argument("--database")
    parser.add_argument("--production-database", help="external production ledger; exposes read-only status and health")
    parser.add_argument("--trust-dir")
    parser.add_argument("--policy", help="host-controlled policy JSON outside the candidate checkout")
    return parser


def main(argv=None):
    args = _build_parser().parse_args(argv)
    try:
        registry = Registry(args.root)
        require(not args.policy or args.trust_dir, "--policy requires --trust-dir")
        require(not args.policy or args.database, "--policy requires --database")
        host = None
        production = None
        policy_sha256 = None
        if args.database:
            from .host import LocalHost
            from .policy import EvidenceAuthority, PolicyEngine
            authority = EvidenceAuthority(args.trust_dir, candidate_root=registry.root) if args.trust_dir else None
            engine, policy = None, None
            if args.policy:
                from .cli import outside_candidate
                policy = read_json(outside_candidate(args.policy, registry.root, "trusted policy"))
                require(isinstance(policy, dict), "trusted policy must be an object")
                engine = PolicyEngine(policy, authority)
                policy_sha256 = hashlib.sha256(canonical(policy)).hexdigest()
            host = LocalHost(registry, args.database, verify_receipt=authority.verify_receipt if authority else None,
                             authorize_action=engine.evaluate_host_action if engine else None,
                             authorize_deferral=engine.evaluate if engine else None,
                             completion_contexts=policy.get("completion_contexts") if policy else None,
                             project_id=authority.config["project_id"] if authority else registry.project.get("id", "xdg"))
        if args.production_database:
            from .production import ProductionStore
            from .cli import outside_candidate
            production = ProductionStore(outside_candidate(args.production_database, registry.root, "production database"))
        try:
            return serve(Server(args.root, args.allow_execution, host,
                                policy_path=args.policy, policy_sha256=policy_sha256, production=production))
        finally:
            if host is not None:
                host.close()
            if production is not None:
                production.close()
    except (ValueError, KeyError, TypeError, OSError) as exc:
        print(f"xdg-mcp: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
