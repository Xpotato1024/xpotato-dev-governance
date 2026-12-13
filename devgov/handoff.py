"""Read back one local pass. Never run project commands or grant authority."""
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import platform
import stat
import sys

from .core import Registry, canonical, read_json, require
from .publication import committed_source_digest, merge_candidate
from .verification import LOG_LIMIT_BYTES, source_snapshot


def _regular(path, limit):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= limit,
            "expected a bounded, regular evidence file: " + path.name)
    return info.st_size


def _check_log(directory, index, name, metadata):
    path = directory / f"{index:03}.{name}.log"
    size = _regular(path, LOG_LIMIT_BYTES)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    expected = {"path": path.name, "captured_bytes": size, "observed_bytes": size, "sha256": digest}
    require(canonical(metadata) == canonical(expected), "missing or changed check log: " + path.name)


def check_report(registry, stage, report, revision, base=None, head=None):
    """Only a clean delivery checkout and its own exact run are comparable.

    The caller chooses the expected stage and Git identities, not the report.
    Base/head are both mandatory for a test-merge comparison. Independent
    evidence authentication and conditional publication remain external.
    """
    plan = registry.plan(stage)
    root = Path(registry.root).resolve()
    path = Path(report)
    if not path.is_absolute():
        path = root / path
    directory = path.parent.resolve(strict=True)
    require(path.name == "result.json" and directory.name.startswith("run-") and
            directory == Path(os.path.abspath(path.parent)), "expected the original verification run")
    path = directory / path.name
    _regular(path, 16 * 1024 * 1024)
    value = read_json(path)
    require(isinstance(value, dict) and path.read_bytes() == canonical(value) + b"\n",
            "not a canonical verification report")
    before = source_snapshot(root)
    require(before["revision"] == revision and not before["dirty"], "expected a clean checkout of the tested revision")
    require((base is None) == (head is None), "both --base and --head are required for a test merge")
    if base is not None:
        candidate = merge_candidate(root, base_sha=base, head_sha=head, tested_sha=revision)
        committed = candidate["source_sha256"]
    else:
        committed = committed_source_digest(root, revision)
    require(before["source_sha256"] == committed, "checkout and committed tree differ")
    expected = {
        "schema_version": 1, "kind": "local_verification", "stage": stage,
        "snapshot": registry.snapshot, "budget_s": plan["budget_s"],
        "status": "pass", "executed": True, "source_error": None, "source_unchanged": True,
        "source_before": before, "source_after": before, "report_path": str(path), "output_dir": str(directory),
        "overall_approval": False, "program_completion_authorized": False, "evidence_authenticated": False,
        "log_limit_bytes_per_stream": LOG_LIMIT_BYTES,
        "environment": {"platform": platform.system(), "python": platform.python_version(),
                        "python_executable": sys.executable, "cwd": str(root)},
    }
    require(canonical({k: value[k] for k in expected}) == canonical(expected),
            "verification failed or does not match this stage, policy, source or environment")
    require(set(value) == expected.keys() | {"checks", "duration_s", "started_at", "finished_at", "note"}
            and isinstance(value["note"], str) and type(value["duration_s"]) in (int, float)
            and value["duration_s"] >= 0, "incomplete or unexpected report fields")
    for stamp in ("started_at", "finished_at"):
        require(isinstance(value[stamp], str) and datetime.fromisoformat(value[stamp]).tzinfo == timezone.utc,
                "invalid report clock")
    checks = value["checks"]
    require(isinstance(checks, list) and len(checks) == len(plan["checks"]) > 0, "incomplete verification plan")
    for index, (check, declared) in enumerate(zip(checks, plan["checks"]), 1):
        require(isinstance(check, dict), "invalid check receipt")
        argv = [sys.executable if item == "{python}" else item for item in declared["argv"]]
        if argv[0] == sys.executable:
            actual = check["argv"]
            prefix = "pycache_prefix=" + str(directory) + os.sep + "pycache-"
            require(isinstance(actual, list) and len(actual) >= 3 and isinstance(actual[2], str) and
                    actual[2].startswith(prefix) and Path(actual[2][len("pycache_prefix="):]).parent == directory,
                    "unexpected verification interpreter")
            argv[1:1] = ["-X", actual[2]]
        facts = {"id": declared["id"], "declared_argv": declared["argv"], "argv": argv,
                 "layer": declared["layer"], "covers": declared["covers"], "declared_timeout_s": declared["timeout_s"],
                 "status": "pass", "reason": None, "exit_code": 0, "source_unchanged": True,
                 "source_after": before, "source_error": None}
        require(canonical({k: check[k] for k in facts}) == canonical(facts), "check does not match the passing plan")
        require(set(check) == facts.keys() | {"logs", "duration_s", "effective_timeout_s"}
                and type(check["duration_s"]) in (int, float) and 0 <= check["duration_s"] <= value["duration_s"]
                and type(check["effective_timeout_s"]) in (int, float)
                and 0 < check["effective_timeout_s"] <= declared["timeout_s"], "invalid check timing or fields")
        require(isinstance(check["logs"], dict) and set(check["logs"]) == {"stdout", "stderr"}, "missing logs")
        for name in ("stdout", "stderr"):
            _check_log(directory, index, name, check["logs"][name])
    require(source_snapshot(root) == before and Registry(root).snapshot == registry.snapshot,
            "checkout or policy changed during the evidence check")
    return {"status": "pass", "kind": "local_receipt_check", "stage": stage, "revision": revision,
            "base_sha": base, "head_sha": head, "source_sha256": before["source_sha256"],
            "snapshot": registry.snapshot, "checks": [item["id"] for item in checks],
            "report_sha256": hashlib.sha256(canonical(value) + b"\n").hexdigest(),
            "executed": False, "overall_approval": False, "program_completion_authorized": False,
            "evidence_authenticated": False}


def pre_push():
    """Opt-in, checkout-local Git guard. Never execute the candidate's tests."""
    # A push can contain tags, deletions or unrelated commits. A local receipt
    # only describes one ordinary branch at HEAD, not any of those operations.
    first = sys.stdin.buffer.readline(4097)
    if not first:
        return 0
    fields = first.split()
    if (len(first) > 4096 or len(fields) != 4 or not fields[2].startswith(b"refs/heads/")
            or not fields[1].strip(b"0") or sys.stdin.buffer.read(1)):
        print("xdg: this guard covers a single branch update, not tags or deletions", file=sys.stderr)
        return 1
    report = os.environ.get("XDG_REPORT")
    if not report:
        print("xdg: first run xdg verify --stage local on the committed revision; "
              "set XDG_REPORT to its report_path for this push", file=sys.stderr)
        return 1
    try:
        check_report(Registry(Path.cwd()), "local", report, fields[1].decode("ascii"))
    except (ValueError, KeyError, TypeError, OSError, RecursionError) as exc:
        print(f"xdg: push refused: {exc}", file=sys.stderr)
        return 1
    return 0
