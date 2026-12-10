"""Installed-package production journey; fixtures do not qualify real models."""
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import time

from devgov.core import Registry, canonical
from devgov.policy import EvidenceAuthority
from devgov.production import ProductionStore
from devgov.production_host import ProductionExecutor
from devgov.project import initialize_project
from devgov.scheduling import build_schedule
from devgov.verification import source_snapshot


def command(argv, root):
    result = subprocess.run(argv, cwd=root, capture_output=True, text=True, timeout=30)
    if result.returncode:
        raise RuntimeError(result.stderr + result.stdout)
    return result.stdout


def prepare(base):
    base = Path(base)
    root, control = base / "project", base / "control"
    control.mkdir(parents=True)
    initialize_project(root, "production-fixture", "Verify independent calculation checks", "Calculation is accepted",
                       [sys.executable, "-c", "import calculation; assert calculation.add(2, 3) == 5"])
    (root / "calculation.py").write_text("def add(a, b):\n    return a + b\n")
    for argv in (["git", "init", "-q"], ["git", "add", "."],
                 ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@localhost", "commit", "-qm", "Fixture"]):
        command(argv, root)
    registry = Registry(root)
    source = source_snapshot(root)
    authority = EvidenceAuthority.create(control / "trust", registry.project["id"], {
        "worker": {"roles": ["runner", "worker"]}, "reviewer": {"roles": ["independent_reviewer"]},
        "owner": {"roles": ["governance_owner"]}, "release": {"roles": ["release_authority"]}}, candidate_root=root)
    policy = {"schema_version": 1, "project_id": registry.project["id"], "snapshot": registry.snapshot,
              "profiles": {"standard": {"allow_deferred": []}}, "nonwaivable": [],
              "debt_budget": {"max_open": 0, "max_risk": 0}, "protected_paths": [],
              "required_gates": {"local": []}, "grants": [
                  {"actor": actor, "actions": actions, "targets": ["product"], "paths": ["*"],
                   "record_ids": ["*"], "stages": ["local"], "profiles": ["standard"]}
                  for actor, actions in [("worker", ["execute"]), ("reviewer", ["review", "accept"]),
                                          ("owner", ["commit_delivery"]), ("release", ["release"])]]}
    (control / "policy.json").write_bytes(canonical(policy))
    checker = control / "check.py"
    checker.write_text('''import json,sys,time
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
import calculation
started=time.monotonic()
assert calculation.add(2,3)==5
time.sleep(0.35)
print(json.dumps({'started':started,'finished':time.monotonic()}))
''')
    review = control / "review.py"
    review.write_text('''import json,sys
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
import calculation
from devgov.policy import EvidenceAuthority
task=json.loads(Path(sys.argv[1]).read_text())
assert calculation.add(-2,3)==1
assert calculation.add(0,0)==0
assert calculation.add(10,-3)==7
request=task['authorization']
payload={key:request[key] for key in ['project_id','target_id','revision','snapshot','source_sha256','scope_version']}
payload.update(kind='obligation',id=task['operation']['id'],production_event='independent_acceptance')
authority=EvidenceAuthority(sys.argv[2],candidate_root=Path.cwd())
print(json.dumps({'receipt':authority.sign('reviewer',payload)}))
''')
    profiles = {}
    for name, actor in [("check", "worker"), ("review", "reviewer")]:
        profiles[name] = {"kind": "machine", "actor": actor, "minimum_demands": {actor: 1}, "writes": False,
                          "argv": [sys.executable, str(checker)] if name == "check" else
                                  [sys.executable, str(review), "{task_file}", str(authority.root)],
                          "timeout_s": 5, "paths": ["calculation.py"], "record_ids": ["REQ-PROJECT"],
                          "observed_events": ["check_pass"] if name == "check" else []}
    config = {"schema_version": 1, "actor_resources": {"worker": "worker", "reviewer": "reviewer"},
              "targets": {"product": {"root": str(root), "workspace_resource": "checkout"}}, "profiles": profiles}
    (control / "config.json").write_bytes(canonical(config))
    now = int(time.time())
    def operation(identifier, actor, phase, deps):
        profile = "review" if actor == "reviewer" else "check"
        return {"id": identifier, "order_id": "order", "requirement_ids": ["AC-PROJECT"], "phase": phase,
                "depends_on": [{"operation_id": dep, "event": "check_pass"} for dep in deps],
                "produces": ["independent_acceptance" if actor == "reviewer" else "check_pass"],
                "state": "pending", "not_before": now, "task_family": profile, "events": {},
                "modes": [{"id": identifier + "-mode", "actor": actor, "kind": "machine", "profile_id": profile,
                           "estimate_key": profile, "duration_s": 1, "setup_s": 0, "demands": {actor: 1},
                           "cost": 0, "eligible": True, "valid_until": None, "qualification_ref": None,
                           "writes": False, "workspace_resource": None}]}
    problem = {"schema_version": 1, "id": "fixture", "revision": "scope-1", "policy_snapshot": registry.snapshot,
               "now": now, "horizon_end": now + 120, "policy": {"wip_limit": 1, "freeze_until": now, "dispatch_grace_s": 5},
               "orders": [{"id": "order", "target_id": "product", "revision": source["revision"],
                           "source_sha256": source["source_sha256"], "scope_version": "1", "required_ids": ["AC-PROJECT"],
                           "priority": 1, "due_at": now + 30, "created_at": now, "released_at": None,
                           "accepted_at": None, "implementers": ["worker"]}],
               "resources": [{"id": name, "kind": "renewable", "capacity": cap, "calendar": []}
                             for name, cap in [("worker", 2), ("reviewer", 1), ("checkout", 1)]],
               "operations": [operation("A", "worker", "verify", []), operation("B", "worker", "verify", []),
                              operation("review", "reviewer", "review", ["A", "B"])],
               "planning_packages": [], "reservations": []}
    database = control / "production.sqlite3"
    (control / "problem.json").write_bytes(canonical(problem))
    return registry, control, database, problem, authority


def run_journey(base):
    registry, control, database, problem, authority = prepare(base)
    with ProductionStore(database) as store:
        store.import_problem(problem)
    executor = ProductionExecutor(registry, database, control / "config.json", control / "policy.json", authority.root)
    reports = []
    for _ in range(5):
        reports.append(executor.run("fixture", max_seconds=5, max_operations=3, max_parallel=2))
        with ProductionStore(database) as store:
            snapshot = store.snapshot("fixture")
        if all(op["state"] == "done" for op in snapshot["operations"]):
            break
        time.sleep(0.2)
    assert all(op["state"] == "done" for op in snapshot["operations"]), [
        {"op": r.get("operation_id"), "claim": r.get("claim"), "errors": r.get("finish", {}).get("evidence_errors"),
         "state": r.get("finish", {}).get("operation_state")} for report in reports for r in report["operations"]]
    assert snapshot["orders"][0]["accepted_at"] is None, "process exit accepted an order"
    checks = [r for report in reports for r in report["operations"] if r.get("operation_id") in {"A", "B"} and r.get("executed")]
    intervals = [json.loads((Path(r["result"]["output_dir"]) / "stdout.log").read_text()) for r in checks]
    assert len(intervals) == 2, reports
    assert max(x["started"] for x in intervals) < min(x["finished"] for x in intervals), "independent checks did not execute concurrently"
    with ProductionStore(database) as store:
        before = store.status("fixture")
        assert before["program_completion_authorized"] is False
        current = store.snapshot("fixture")
        order = current["orders"][0]
        now = int(time.time())
        payload = {"project_id": registry.project["id"], "target_id": order["target_id"], "revision": order["revision"],
                   "snapshot": registry.snapshot, "source_sha256": order["source_sha256"], "scope_version": order["scope_version"],
                   "kind": "completion", "id": "order", "production_event": "order_acceptance"}
        envelope = authority.sign("release", payload)
        evidence = {"source_sha256": order["source_sha256"], "observed_at": now, "evidence_ref": "fixture-signed-order-acceptance"}
        def verify(event, supplied, bindings):
            proof = authority.verify_receipt(envelope, {**payload, "required_role": "release_authority",
                "implementers": bindings["implementers"]}, datetime.now(timezone.utc).isoformat())
            return {"valid": True, "actor": proof["actor"], "roles": proof["roles"]}
        accepted = store.accept_order("fixture", "order", now=now, evidence=evidence, verify_evidence=verify)
        assert accepted.get("accepted") is True
    with ProductionStore(database) as store:
        restored = store.snapshot("fixture")
        assert restored["orders"][0]["accepted_at"] is not None
        assert len(store.attempts("fixture")) == 3
        assert not store.status("fixture")["program_completion_authorized"]
    # Pure planning through the installed MCP boundary must still return no grant.
    from devgov.mcp import Server
    server = Server(registry.root)
    pure = server.call("xdg_production_plan", {"problem": problem})
    assert pure["permission_granted"] is False
    assert server.call("xdg_production_verify", {"problem": problem, "plan": pure})["valid"]
    return {"status": "pass", "installed_module": __import__("devgov").__file__,
            "actual_parallel_process_overlap": True, "typed_check_then_independent_review": True,
            "worker_exit_did_not_accept_order": True, "independent_order_acceptance": True,
            "restart_preserved_three_attempts": True, "mcp_planning_and_independent_verification": True,
            "program_completion_authorized": False, "commercial_model_qualification": False}


if __name__ == "__main__":
    print(json.dumps(run_journey(sys.argv[1]), ensure_ascii=False))
