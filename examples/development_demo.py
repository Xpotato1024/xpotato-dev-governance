"""Replay the MCP version fix from PR #21 and test the lifetime of a review."""
from importlib.metadata import version
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from devgov.core import digest, require
from devgov.policy import EvidenceAuthority
from devgov.project import initialize_project


REPO = Path(__file__).resolve().parents[1]
BEFORE = "5077e990fc4c89098b4d5e9585211e311fb96f56"
AFTER = "34202a6d2b8d5dda425f21ce475b755cb388f297"
CHECK = """\
from importlib.metadata import version
from importlib.util import module_from_spec, spec_from_file_location

# Load only the historical adapter, resolving its imports against installed XDG.
spec = spec_from_file_location("devgov.replay", "mcp.py")
adapter = module_from_spec(spec)
spec.loader.exec_module(adapter)
reply = adapter.Server(".").handle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                    "params": {"protocolVersion": "2025-06-18"}})
reported = reply["result"]["serverInfo"]["version"]
print(reported)
raise SystemExit(int(reported != version("xpotato-dev-governance")))
"""


def replay(base):
    root = base / "project"
    root.mkdir()
    candidate = root / "mcp.py"

    def snapshot(commit):
        try:
            return subprocess.check_output(["git", "show", f"{commit}:devgov/mcp.py"], cwd=REPO)
        except subprocess.CalledProcessError:
            raise SystemExit(f"Missing {commit}. Use a full Git clone as described in docs/development-demo.md.")

    def xdg(*args, expected=0):
        result = subprocess.run([sys.executable, "-m", "devgov", "--root", root, *args],
                                cwd=REPO, capture_output=True, text=True, timeout=80)
        require(result.returncode == expected, result.stderr or result.stdout)
        return json.loads(result.stdout)

    def verify(label, expected, reported):
        report = xdg("verify", "--stage", "local", expected=expected)
        check, = report["checks"]
        path = Path(report["output_dir"]) / check["logs"]["stdout"]["path"]
        actual = path.read_text().strip()
        require(actual == reported and check["exit_code"] == expected and report["source_unchanged"]
                and report["status"] == ("failed" if expected else "pass")
                and not report["program_completion_authorized"],
                f"Unexpected check result: {report}")
        print(f"{label}  MCP={actual}  verify={report['status']}  completion={report['program_completion_authorized']}")
        return report

    old, fixed = snapshot(BEFORE), snapshot(AFTER)
    initialize_project(root, "mcp-demo", "Report the installed version",
                       "MCP serverInfo.version matches package metadata", ["{python}", "check.py"])
    (root / "check.py").write_text(CHECK)
    candidate.write_bytes(old)
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    subprocess.run(["git", "-c", "user.name=XDG Demo", "-c", "user.email=demo@example.invalid",
                    "commit", "--no-gpg-sign", "-qm", "Reproduce the MCP version mismatch"], cwd=root, check=True)
    verify("before", 1, "0.4.1")
    candidate.write_bytes(fixed)
    installed = version("xpotato-dev-governance")
    report = verify("fixed", 0, installed)

    # Disposable fixture identities. Never sign a real review with an implementer's process.
    trust = EvidenceAuthority.create(base / "trust", "mcp-demo",
                                     {"reader": {"roles": ["independent_reviewer"]}}, root)

    def host(action, *args):
        return xdg("host", action, "--database", base / "state.db", "--trust-dir", trust.root, *args)

    state = host("init", "--implementer", "author")
    source = report["source_before"]
    receipt = trust.sign("reader", {
        "target_id": "product", "revision": source["revision"], "snapshot": report["snapshot"],
        "source_sha256": source["source_sha256"], "kind": "obligation", "id": "OBL-PROJECT",
        "observation": {"state": "accepted", "receipts": [
            {"id": "AC-PROJECT", "status": "pass", "evidence_ref": "sha256:" + digest(report)}]}})
    path = base / "review.json"
    path.write_text(json.dumps(receipt))
    host("ingest", "--input", path)
    reopened = host("status")
    require(not state["evidence_authenticated"] and reopened["evidence_authenticated"] and
            not reopened["program_completion_authorized"] and
            [job["phase"] for job in reopened["dispatchable"]] == ["audit"], "Expected pending audit")
    print(f"new process  reviewed={reopened['evidence_authenticated']}  next={reopened['dispatchable'][0]['phase']}"
          f"  completion={reopened['program_completion_authorized']}")

    candidate.write_bytes(fixed + b"\n# Additional edit after review\n")
    updated = verify("edited", 0, installed)
    current = host("sync")
    invalidated, = [e for e in host("events") if e["kind"] == "receipt_invalidated"]
    same_head = source["revision"] == updated["source_before"]["revision"]
    require(same_head and current["source_sha256"] == updated["source_before"]["source_sha256"]
            and current["source_sha256"] != source["source_sha256"] and not current["evidence_authenticated"]
            and not current["program_completion_authorized"] and current["structural"]["required_blockers"]
            and "source_sha256" in invalidated["payload"]["reason"], "Expected review to be invalidated")
    print(f"same HEAD={same_head}  reviewed={current['evidence_authenticated']}  {invalidated['kind']}")
    print(invalidated["payload"]["reason"])


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="xdg-mcp-demo-") as temporary:
        replay(Path(temporary))
