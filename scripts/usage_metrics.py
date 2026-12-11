"""Measure this repository's Bootstrap CI attempts. Never send client telemetry."""
import argparse
from collections import Counter
from importlib import metadata
import json
import math
import os
from pathlib import Path
import re
from statistics import median


def require(condition):
    if not condition:
        raise ValueError("invalid usage record")


def check_row(row):
    """Validate imported JSONL as well as newly collected data."""
    base = {"run", "attempt", "event", "version", "status"}
    require(type(row) is dict and base <= row.keys())
    require(all(type(row[k]) is int and row[k] > 0 for k in ("run", "attempt")))
    require(row["event"] in ("push", "pull_request"))
    require(row["version"] is None or re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", row["version"]))
    if row["status"] in ("missing", "invalid"):
        require(row.keys() == base)
        return
    require(row.keys() == base | {"revision", "source_sha256", "unchanged", "duration_s",
                                   "checks", "unpassed"})
    require(re.fullmatch("[0-9a-f]{40}", row["revision"]))
    require(re.fullmatch("[0-9a-f]{64}", row["source_sha256"]))
    require(type(row["unchanged"]) is bool)
    require(type(row["duration_s"]) in (int, float) and 0 <= row["duration_s"] < math.inf)
    require(type(row["checks"]) is int and row["checks"] > 0)
    require(type(row["unpassed"]) is list and len(row["unpassed"]) <= row["checks"])
    require(all(re.fullmatch(r"CHK-[0-9]+", key) for key in row["unpassed"]))
    require(len(row["unpassed"]) == len(set(row["unpassed"])))
    passed = row["unchanged"] and not row["unpassed"]
    require(row["status"] == ("pass" if passed else "failed"))


def sample(run, attempt, event, version, report, expected_revision=None):
    """Only project non-sensitive fields. Older logs may lack an installed version."""
    base = dict(run=run, attempt=attempt, event=event, version=version)
    if report is None:
        return dict(base, status="missing")
    try:
        require(report["kind"] == "local_verification" and report["schema_version"] == 1)
        require(report["stage"] == "pr" and report["executed"] is True)
        require(report["program_completion_authorized"] is False)
        before = report["source_before"]
        require(before["dirty"] is False)
        require(expected_revision is None or expected_revision == before["revision"])
        if report["source_unchanged"]:
            require(before == report["source_after"])
        checks = report["checks"]
        require(type(checks) is list and len({c["id"] for c in checks}) == len(checks))
        require(all(re.fullmatch(r"CHK-[0-9]+", c["id"]) and
                    c["status"] in ("pass", "failed", "error", "timeout", "not_run")
                    for c in checks))
        row = dict(base, status=report["status"], revision=before["revision"],
                   source_sha256=before["source_sha256"], unchanged=report["source_unchanged"],
                   duration_s=report["duration_s"], checks=len(checks),
                   unpassed=[c["id"] for c in checks if c["status"] != "pass"])
        check_row(row)
        return row
    except (TypeError, ValueError, KeyError):
        return dict(base, status="invalid")


def collect(directory):
    """An ambiguous or malformed receipt cannot become a successful attempt."""
    paths = list(directory.glob("run-*/result.json"))
    report = None
    if paths:
        try:
            require(len(paths) == 1)
            report = json.loads(paths[0].read_bytes())
            require(isinstance(report, dict))
        except (OSError, ValueError):
            report = {}
    try:
        version = metadata.version("xpotato-dev-governance")
    except metadata.PackageNotFoundError:
        version = None
    return sample(int(os.environ["GITHUB_RUN_ID"]), int(os.environ["GITHUB_RUN_ATTEMPT"]),
                  os.environ["GITHUB_EVENT_NAME"], version, report, os.environ["GITHUB_SHA"])


def coverage(records, inventory):
    """Compare available rows with completed GitHub runs, including prior attempts."""
    eligible = {}
    for item in inventory:
        check_row(dict(item, version=None, status="missing"))
        for attempt in range(1, item["attempt"] + 1):
            eligible[item["run"], attempt] = item["event"]
    matching = sum(eligible.get(key) == row["event"] for key, row in records.items())
    return dict(eligible_attempts=len(eligible), matched=matching,
                absent=len(eligible) - matching, unmatched_records=len(records) - matching)


def summarize(records, version=None, inventory=None):
    unique = {}
    for row in records:
        check_row(row)
        key = row["run"], row["attempt"]
        if unique.setdefault(key, row) != row:
            raise ValueError(f"conflicting rows for {key}")
    rows = [r for r in unique.values() if version is None or r["version"] == version]
    valid = [r for r in rows if r["status"] in ("pass", "failed")]
    times = sorted(r["duration_s"] for r in valid)
    statuses = Counter(r["status"] for r in rows)
    result = dict(runs=len({r["run"] for r in rows}), attempts=len(rows),
                  by_event={e: dict(Counter(r["status"] for r in rows if r["event"] == e))
                            for e in ("pull_request", "push")},
                  measured=len(valid), passed=statuses["pass"], failed=statuses["failed"],
                  missing=statuses["missing"], invalid=statuses["invalid"],
                  unknown_version=sum(r["version"] is None for r in valid),
                  distinct_revisions=len({r["revision"] for r in valid}),
                  unchanged=sum(r["unchanged"] for r in valid),
                  check_slots=sum(r["checks"] for r in valid),
                  unpassed=dict(Counter(k for r in valid for k in r["unpassed"])),
                  median_s=round(median(times), 3) if times else None,
                  p95_s=round(times[math.ceil(0.95 * len(times)) - 1], 3) if times else None)
    if inventory is not None:
        require(version is None)
        result["coverage"] = coverage(unique, inventory)
    return result


def read_rows(path):
    for line in path.read_text(encoding="utf-8").splitlines():
        yield json.loads(line)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("collect").add_argument("directory", type=Path)
    summary = commands.add_parser("summarize")
    summary.add_argument("files", type=Path, nargs="+")
    selection = summary.add_mutually_exclusive_group()
    selection.add_argument("--version")
    selection.add_argument("--inventory", type=Path)
    args = parser.parse_args()
    if args.action == "collect":
        row = collect(args.directory)
        check_row(row)
        print(json.dumps(row, separators=(",", ":")))
    else:
        rows = (row for path in args.files for row in read_rows(path))
        inventory = read_rows(args.inventory) if args.inventory else None
        print(json.dumps(summarize(rows, args.version, inventory), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
