"""Real installed-consumer journey, executed by a fresh venv outside the source tree."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from devgov.core import Registry, canonical
from devgov.continuity import observation_digest
from devgov.host import LocalHost
from devgov.policy import EvidenceAuthority, PolicyEngine
from devgov.verification import source_snapshot


ROOT = Path(sys.argv[1]).resolve()
CONTROL = Path(sys.argv[2]).resolve()
XDG = str(Path(sys.executable).parent / "xdg")


def command(argv, expected=0, cwd=ROOT):
    result = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=30,
                            env={k: v for k, v in os.environ.items() if k != "PYTHONPATH"})
    if result.returncode != expected:
        raise AssertionError(f"{argv!r} returned {result.returncode}, expected {expected}: {result.stderr[-4000:]} {result.stdout[-2000:]}")
    return json.loads(result.stdout) if result.stdout.strip().startswith("{") else result.stdout


ROOT.mkdir(parents=True)
CONTROL.mkdir(parents=True)
command([XDG, "--root", str(ROOT), "init", "--project-id", "installed-fixture",
         "--goal", "Round trip Japanese rows through the CSV application",
         "--criterion", "The installed application's CSV encoder and decoder preserve headers, Japanese text and quoted commas",
         "--check-argv", json.dumps([sys.executable, "check_csv.py"])])
(ROOT / "check_csv.py").write_text(
    "from csv_app import round_trip\nrows=[['name','note'],['太郎','quoted, comma']]\nassert round_trip(rows)==rows\nprint('real CSV round trip passed')\n")
command(["git", "init", "-q"])
command(["git", "add", "."])
command(["git", "-c", "user.name=XDG acceptance", "-c", "user.email=fixture@localhost", "commit", "-qm", "Explicit fixture scope"])
before = command([XDG, "--root", str(ROOT), "verify", "--stage", "pr"], expected=1)
assert before["status"] == "failed"
registry = Registry(ROOT)
revision = command(["git", "rev-parse", "HEAD"]).strip()
authority = EvidenceAuthority.create(CONTROL / "trust", "installed-fixture", {
    "worker": {"roles": ["worker"]}, "reviewer": {"roles": ["independent_reviewer"]},
    "release": {"roles": ["release_authority"]}, "owner": {"roles": ["governance_owner"]},
}, candidate_root=ROOT)
policy = {"schema_version": 1, "project_id": "installed-fixture", "snapshot": registry.snapshot,
    "profiles": {"standard": {"allow_deferred": []}}, "nonwaivable": ["required_contract_violation"],
    "debt_budget": {"max_open": 0, "max_risk": 0}, "protected_paths": [],
    "required_gates": {"local": []},
    "completion_contexts": {"product": {"stage": "local", "profile": "standard",
        "paths": ["csv_app.py"], "record_ids": ["REQ-PROJECT"]}},
    "grants": [{"actor": actor, "actions": actions, "targets": ["product"],
                "paths": ["*"], "record_ids": ["*"], "stages": ["local"], "profiles": ["standard"]}
               for actor, actions in [("worker", ["execute"]), ("reviewer", ["review"]), ("release", ["release"])]]}
(CONTROL / "policy.json").write_bytes(canonical(policy))
engine = PolicyEngine(policy, authority)
database = CONTROL / "state.sqlite3"
worker = CONTROL / "worker.py"
worker.write_text("from pathlib import Path\nPath('csv_app.py').write_text(" + repr(
    "import csv, io\ndef round_trip(rows):\n    stream=io.StringIO(newline='')\n    csv.writer(stream).writerows(rows)\n    stream.seek(0)\n    return list(csv.reader(stream))\n") + ")\nprint('implemented CSV application')\n")
reviewer = CONTROL / "review.py"
reviewer.write_text('''import json,sys,hashlib
from pathlib import Path
from devgov.core import Registry,canonical
from devgov.continuity import observation_digest
from devgov.policy import EvidenceAuthority
from devgov.verification import run_verification,source_snapshot
task=json.loads(Path(sys.argv[1]).read_text()); claim=task['claim']; root=Path.cwd()
actor=sys.argv[3]; authority=EvidenceAuthority(sys.argv[2], candidate_root=root)
base={'target_id':claim['target'],'revision':claim['revision'],'snapshot':claim['snapshot'],
      'kind':claim['kind'],'id':claim['subject'],'source_sha256':source_snapshot(root)['source_sha256']}
if claim['phase']=='completion':
    base['observation_digest']=observation_digest(task['state'])
    base['completion_context_sha256']=task['authorization']['completion_context_sha256']
else:
    report=run_verification(Registry(root),'pr',root/'.evidence/review')
    if report['status']!='pass': raise SystemExit(7)
    proof='sha256:'+hashlib.sha256(canonical(report)).hexdigest()
    if claim['kind']=='obligation':
        obs={'state':'accepted','receipts':[{'id':c['id'],'status':'pass','evidence_ref':proof}
             for c in task['obligation']['criteria']]}
    elif claim['kind']=='audit':
        obs={'status':'pass','evidence_ref':proof,'coverage_ref':proof,'unassessed_scope':[]}
    else: raise SystemExit(8)
    base['observation']=obs
print(json.dumps({'receipt':authority.sign(actor,base)}))
''')
profiles = {}
for phase, actor in [("implement", "worker"), ("review", "reviewer"), ("audit", "reviewer"), ("completion", "release")]:
    argv = [sys.executable, str(worker)] if phase == "implement" else [sys.executable, str(reviewer), "{task_file}", str(authority.root), actor]
    profiles[phase] = {"actor": actor, "argv": argv, "timeout_s": 20, "idempotent": True,
                       "paths": ["csv_app.py"], "record_ids": ["REQ-PROJECT"], "risk_profile": "standard", "stage": "local"}
(CONTROL / "profiles.json").write_bytes(canonical(profiles))
command([XDG, "--root", str(ROOT), "host", "init", "--database", str(database), "--implementer", "worker"])
first = command([XDG, "--root", str(ROOT), "host", "run", "--database", str(database),
                 "--trust-dir", str(authority.root), "--policy", str(CONTROL / "policy.json"),
                 "--profiles", str(CONTROL / "profiles.json"), "--max-steps", "1", "--max-seconds", "30"])
assert first["status"] == "paused_budget" and not first["target"]["program_completion_authorized"]
with LocalHost(registry, database, authority.verify_receipt, authorize_action=engine.evaluate_host_action,
               authorize_deferral=engine.evaluate, completion_contexts=policy["completion_contexts"],
               project_id="installed-fixture") as host:
    recovered = host.status("product")
    assert any(w["phase"] == "review" for w in recovered["dispatchable"]), recovered
result = command([XDG, "--root", str(ROOT), "host", "run", "--database", str(database),
                  "--trust-dir", str(authority.root), "--policy", str(CONTROL / "policy.json"),
                  "--profiles", str(CONTROL / "profiles.json"), "--max-steps", "10", "--max-seconds", "5"])
assert result["status"] == "completed", result
with LocalHost(registry, database, authority.verify_receipt, authorize_action=engine.evaluate_host_action,
               authorize_deferral=engine.evaluate, completion_contexts=policy["completion_contexts"],
               project_id="installed-fixture") as host:
    assert host.status("product")["program_completion_authorized"]
    completed_digest = observation_digest(host.observations("product"))
    reopened = host.add_finding("product", {"id": "F-new", "severity": "blocking", "disposition": "open",
        "description": "Newly discovered header-normalization requirement needs explicit disposition", "owner": "worker"}, "reviewer")
    assert not reopened["program_completion_authorized"]
    assert any(w["kind"] == "finding" for w in reopened["dispatchable"])
    future = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
    assert host.health("product", now=future)["status"] == "stale"
    event_count = len(host.events("product", limit=1000))
print(json.dumps({"status":"pass","installed_module":__import__('devgov').__file__,
    "initial_missing_implementation_failed":True,"worker_exit_did_not_complete":True,
    "restart_resumed_review":True,"independent_signed_review_audit_completion":True,
    "new_discovery_reopened_target":True,"watchdog_detected_stale_scheduler":True,
    "completion_observation_digest":completed_digest,"durable_event_count":event_count}))
