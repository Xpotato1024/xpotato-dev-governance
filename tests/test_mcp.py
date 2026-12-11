from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import select
import shutil
import subprocess
import sys
import tempfile
import unittest

from devgov.continuity import observation_digest
from devgov.core import Registry, canonical
from devgov.host import LocalHost, completion_context_sha256
from devgov.mcp import PROTOCOL_VERSION, Server
from devgov.policy import EvidenceAuthority, PolicyEngine
from devgov.project import initialize_project
from devgov.verification import source_snapshot


ROOT = Path(__file__).resolve().parents[1]


class McpTests(unittest.TestCase):
    def handshake(self, server):
        result = server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": PROTOCOL_VERSION, "capabilities": {}, "clientInfo": {"name": "fixture", "version": "1"}}})
        self.assertEqual(result["result"]["protocolVersion"], PROTOCOL_VERSION)
        self.assertIsNone(server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}))

    def test_requires_initialization_and_readonly_default(self):
        server = Server(ROOT)
        request = {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}
        self.assertIn("error", server.handle(request))
        self.handshake(server)
        names = {tool["name"] for tool in server.handle(request)["result"]["tools"]}
        self.assertIn("xdg_reconcile", names)
        self.assertNotIn("xdg_verify", names)
        self.assertIn("error", server.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                              "params": {"name": "xdg_verify", "arguments": {"stage": "pr"}}}))

    def test_tools_validate_arguments_and_do_not_read_arbitrary_files(self):
        server = Server(ROOT)
        self.handshake(server)
        for args in [{"id": "POL-001", "path": "/etc/passwd"}, {"id": 3}]:
            result = server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                    "params": {"name": "xdg_record", "arguments": args}})
            self.assertTrue(result["result"]["isError"])

    def test_actual_stdio_lifecycle_and_context_response(self):
        messages = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": PROTOCOL_VERSION}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
                "name": "xdg_context", "arguments": {"paths": ["devgov/core.py"]}}},
            {"jsonrpc": "2.0", "id": 3, "method": "ping"},
        ]
        proc = subprocess.run([sys.executable, "-m", "devgov.mcp", "--root", str(ROOT)],
                              input="".join(json.dumps(m) + "\n" for m in messages), capture_output=True, text=True, timeout=15)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        responses = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual([r["id"] for r in responses], [1, 2, 3])
        from importlib.metadata import PackageNotFoundError, version
        try:
            installed = version("xpotato-dev-governance")
        except PackageNotFoundError:
            installed = "unknown"
        self.assertEqual(responses[0]["result"]["serverInfo"]["version"], installed)
        result = responses[1]["result"]
        self.assertFalse(result["isError"])
        self.assertIn("snapshot", result["structuredContent"])
        self.assertEqual(json.loads(result["content"][0]["text"]), result["structuredContent"])

    def test_bad_json_and_duplicate_keys_do_not_crash_server(self):
        proc = subprocess.run([sys.executable, "-m", "devgov.mcp", "--root", str(ROOT)],
                              input='{"id":1,"id":2}\nnot-json\n', capture_output=True, text=True, timeout=15)
        self.assertEqual(proc.returncode, 0)
        self.assertEqual([json.loads(line)["error"]["code"] for line in proc.stdout.splitlines()], [-32700, -32700])

    def test_persistent_host_rejects_policy_changed_after_server_start(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "project"
            shutil.copytree(ROOT / "governance", root / "governance")
            registry = Registry(root)
            with LocalHost(registry, Path(temporary) / "state.sqlite3",
                           source_observer=lambda: "a" * 64) as host:
                host.initialize("product", "candidate", ["worker"])
                server = Server(root, allow_execution=True, host=host)
                self.handshake(server)
                self.assertEqual(server.call("xdg_host_status", {"target": "product"})["snapshot"],
                                 registry.snapshot)
                path = root / "governance" / "project.json"
                project = json.loads(path.read_text())
                project["budgets"]["max_reconcile_candidates"] += 1
                path.write_text(json.dumps(project))
                current = Registry(root)
                self.assertNotEqual(current.snapshot, registry.snapshot)
                for name in ("xdg_host_status", "xdg_host_health", "xdg_ingest"):
                    with self.subTest(name=name):
                        arguments = {"target": "product"}
                        if name == "xdg_ingest":
                            arguments["envelope"] = {}
                        response = server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                                  "params": {"name": name, "arguments": arguments}})
                        self.assertTrue(response["result"]["isError"])
                        self.assertIn("rebase", response["result"]["content"][0]["text"])
                # Ordinary reads use the new registry, while authenticated host
                # observations remain fenced until an explicit policy rebase.
                self.assertEqual(server.call("xdg_context", {"paths": ["devgov/core.py"]})["snapshot"],
                                 current.snapshot)

    def test_policy_requires_trust_database_and_external_location(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            root = base / "project"
            shutil.copytree(ROOT / "governance", root / "governance")
            authority = EvidenceAuthority.create(base / "trust", "fixture", {"owner": {"roles": ["governance_owner"]}})
            common = [sys.executable, "-m", "devgov.mcp", "--root", str(root)]
            cases = [(["--policy", str(base / "policy.json")], "requires --trust-dir"),
                     (["--policy", str(base / "policy.json"), "--trust-dir", str(authority.root)], "requires --database"),
                     (["--policy", str(root / "policy.json"), "--trust-dir", str(authority.root),
                       "--database", str(base / "state.sqlite3")], "outside the candidate")]
            for arguments, message in cases:
                with self.subTest(message=message):
                    process = subprocess.run(common + arguments, input="", capture_output=True, text=True, timeout=10)
                    self.assertEqual(process.returncode, 2)
                    self.assertIn(message, process.stderr)

    def test_real_mcp_retains_signed_deferral_and_rejects_live_policy_changes(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            root, control = base / "project", base / "control"
            control.mkdir()
            initialize_project(root, "mcp-fixture", "Scoped fixture", "Independent fixture proof",
                               [sys.executable, "-c", "pass"])
            path = root / "governance" / "continuity.json"
            continuity = json.loads(path.read_text())
            optional = deepcopy(continuity["obligations"][0])
            optional.update(id="OBL-OPTIONAL", title="Optional cleanup")
            optional["criteria"][0]["id"] = "AC-OPTIONAL"
            continuity["obligations"].append(optional)
            continuity["targets"]["product"]["optional_ids"] = [optional["id"]]
            path.write_bytes(canonical(continuity))
            for argv in (["git", "init", "-q"], ["git", "add", "."],
                         ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@localhost", "commit", "-qm", "Fixture"]):
                subprocess.run(argv, cwd=root, check=True, capture_output=True)
            registry = Registry(root)
            source = source_snapshot(root)
            authority = EvidenceAuthority.create(control / "trust", "mcp-fixture", {
                "worker": {"roles": ["worker"]}, "reviewer": {"roles": ["independent_reviewer"]},
                "owner": {"roles": ["governance_owner"]}, "release": {"roles": ["release_authority"]}}, candidate_root=root)
            policy = {"schema_version": 1, "project_id": "mcp-fixture", "snapshot": registry.snapshot,
                      "required_gates": {"local": []}, "profiles": {"standard": {"allow_deferred": ["technical_debt"]}},
                      "nonwaivable": [], "debt_budget": {"max_open": 1, "max_risk": 1}, "protected_paths": [],
                      "completion_contexts": {"product": {"stage": "local", "profile": "standard",
                          "paths": ["governance/continuity.json"], "record_ids": ["REQ-PROJECT"]}},
                      "grants": [{"actor": "owner", "actions": ["waive"], "targets": ["product"],
                                  "paths": ["*"], "record_ids": ["REQ-PROJECT"]},
                                 {"actor": "release", "actions": ["release"], "targets": ["product"],
                                  "paths": ["governance/continuity.json"], "record_ids": ["REQ-PROJECT"],
                                  "stages": ["local"], "profiles": ["standard"]}]}
            policy_path = control / "policy.json"
            policy_path.write_bytes(canonical(policy))
            engine, database = PolicyEngine(policy, authority), control / "state.sqlite3"
            now = datetime.now(timezone.utc)
            binding = {"project_id": "mcp-fixture", "target_id": "product", "revision": source["revision"],
                       "snapshot": registry.snapshot, "source_sha256": source["source_sha256"]}
            def signed(actor, kind, identifier, **values):
                return authority.sign(actor, {**binding, "kind": kind, "id": identifier, **values}, now=now.isoformat())
            waiver = signed("owner", "waiver", "W-optional", subject_kind="obligation", subject_id="OBL-OPTIONAL",
                            scope=[], record_ids=["REQ-PROJECT"], profile="standard", target_stage="local",
                            risk=1, category="technical_debt", reason="bounded cleanup", owner="worker",
                            expires_at=(now + timedelta(minutes=30)).isoformat(), exit_condition="next cleanup",
                            evidence_ref="fixture-waiver-evidence")
            with LocalHost(registry, database, authority.verify_receipt, project_id="mcp-fixture",
                           authorize_action=engine.evaluate_host_action, authorize_deferral=engine.evaluate,
                           completion_contexts=policy["completion_contexts"]) as host:
                host.initialize("product", source["revision"], ["worker"])
                host.ingest("product", signed("reviewer", "obligation", "OBL-PROJECT", observation={
                    "state": "accepted", "receipts": [{"id": "AC-PROJECT", "status": "pass", "evidence_ref": "fixture-proof"}]}))
                host.ingest("product", signed("reviewer", "obligation", "OBL-OPTIONAL", observation={
                    "state": "deferred", "waiver_ref": "W-optional", "waiver": waiver, "evidence_ref": "fixture-proof",
                    "next_review_at": (now + timedelta(minutes=15)).isoformat()}))
                host.ingest("product", signed("reviewer", "audit", "AUD-PROJECT", observation={
                    "status": "pass", "evidence_ref": "fixture-proof", "coverage_ref": "all-fixture-scope", "unassessed_scope": []}))
                completed = host.ingest("product", signed("release", "completion", "product",
                    completion_context_sha256=completion_context_sha256(policy["completion_contexts"]["product"]),
                    observation_digest=observation_digest(host.observations("product"))))
                self.assertTrue(completed["program_completion_authorized"])
            common = [sys.executable, "-m", "devgov.mcp", "--root", str(root), "--database", str(database),
                      "--trust-dir", str(authority.root)]
            initialize = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": PROTOCOL_VERSION}}
            initialized = {"jsonrpc": "2.0", "method": "notifications/initialized"}
            status = {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                      "params": {"name": "xdg_host_status", "arguments": {"target": "product"}}}
            missing = subprocess.run(common, input="".join(json.dumps(m) + "\n" for m in [initialize, initialized, status]),
                                     capture_output=True, text=True, timeout=10)
            response = json.loads(missing.stdout.splitlines()[-1])["result"]
            self.assertTrue(response["isError"])
            self.assertIn("policy-bound completion requires a configured action authorizer", response["content"][0]["text"])
            process = subprocess.Popen(common + ["--policy", str(policy_path)], stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            def exchange(message, response=True):
                process.stdin.write(json.dumps(message) + "\n")
                process.stdin.flush()
                if response:
                    self.assertTrue(select.select([process.stdout], [], [], 10)[0], "MCP response timed out")
                    return json.loads(process.stdout.readline())
            try:
                exchange(initialize)
                exchange(initialized, response=False)
                result = exchange(status)["result"]
                self.assertFalse(result["isError"])
                self.assertTrue(result["structuredContent"]["program_completion_authorized"])
                policy["debt_budget"]["max_open"] = 0
                policy_path.write_bytes(canonical(policy))
                result = exchange(status)["result"]
                self.assertTrue(result["isError"])
                self.assertIn("trusted policy changed", result["content"][0]["text"])
                context = {**status, "params": {"name": "xdg_context", "arguments": {"paths": ["app.py"]}}}
                self.assertFalse(exchange(context)["result"]["isError"])
            finally:
                process.communicate(timeout=10)
            self.assertEqual(process.returncode, 0)
