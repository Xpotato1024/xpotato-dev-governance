"""Measure XDG's real local control path and check its acceptance inventory.

The result is measured local evidence, not an independent acceptance receipt.
No model/API calls or target acceptance are performed by this script.
"""
import argparse
import ast
from datetime import datetime, timezone
import fnmatch
import hashlib
import json
import math
from pathlib import Path, PurePosixPath
import platform
import statistics
import subprocess
import sys
import tempfile
import time

SOURCE_ROOT = Path(__file__).resolve().parents[1]
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

from devgov.context import benchmark_context, build_packet, token_counter
from devgov.continuity import reconcile
from devgov.core import Registry, canonical, read_json, require
from devgov.host import LocalHost
from devgov.verification import _output_base, source_snapshot


def runnable_checks(root, reference, project):
    """Return declared checks that actually discover/execute this Python file."""
    tree = ast.parse((root / reference).read_text(encoding="utf-8"), filename=reference)
    methods = sum(isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and
                  node.name.startswith("test_") for node in ast.walk(tree))
    matched = []
    for identifier, check in project["checks"].items():
        argv = check["argv"]
        if reference in argv:
            matched.append(identifier)
            continue
        if "unittest" not in argv or "discover" not in argv or methods == 0:
            continue
        start = argv[argv.index("-s") + 1] if "-s" in argv else "."
        pattern = argv[argv.index("-p") + 1] if "-p" in argv else "test*.py"
        relative = PurePosixPath(reference)
        if relative.is_relative_to(PurePosixPath(start)) and fnmatch.fnmatchcase(relative.name, pattern):
            matched.append(identifier)
    scheduled = {check for stage in project["stages"].values() for check in stage["checks"]}
    return {"check_ids": sorted(set(matched) & scheduled), "test_definitions": methods}


def validate_inventory(root, manifest=None, registry=None):
    """Validate traceability only: metadata never authorizes target completion."""
    root = Path(root).resolve()
    registry = registry or Registry(root)
    manifest = read_json(root / "governance/development-target.json") if manifest is None else manifest
    errors, rows = [], []
    if not isinstance(manifest, dict) or manifest.get("schema_version") != 1:
        return {"status": "failed", "errors": ["unsupported development target schema"], "capabilities": [],
                "program_completion_authorized": False, "evidence_authenticated": False}
    requirements = manifest.get("requirements")
    require(isinstance(requirements, list) and requirements, "development target requires capabilities")
    obligations = {o["id"] for o in registry.continuity["obligations"]}
    seen, covered = set(), set()
    for capability in requirements:
        require(isinstance(capability, dict), "capability must be an object")
        identifier = capability.get("id")
        if not isinstance(identifier, str) or not identifier or identifier in seen:
            errors.append(f"duplicate or invalid capability ID: {identifier!r}")
        seen.add(identifier)
        obligation = capability.get("obligation")
        if obligation not in obligations:
            errors.append(f"{identifier}: unknown obligation {obligation!r}")
        else:
            covered.add(obligation)
        if not isinstance(capability.get("acceptance"), str) or not capability["acceptance"].strip():
            errors.append(f"{identifier}: missing acceptance statement")
        references = capability.get("verification", [])
        if not isinstance(references, list) or not references:
            errors.append(f"{identifier}: verification references required")
            references = []
        mapped = []
        for reference in references:
            if not isinstance(reference, str):
                errors.append(f"{identifier}: invalid verification path")
                continue
            path = PurePosixPath(reference)
            if path.is_absolute() or ".." in path.parts or str(path) != reference:
                errors.append(f"{identifier}: verification path must be repository relative: {reference}")
                continue
            actual = root / reference
            if not actual.is_file() or not actual.resolve().is_relative_to(root):
                errors.append(f"{identifier}: missing or external verification file: {reference}")
                continue
            detail = {"path": reference, "sha256": hashlib.sha256(actual.read_bytes()).hexdigest()}
            if actual.suffix == ".py":
                try:
                    detail.update(runnable_checks(root, reference, registry.project))
                except (SyntaxError, IndexError) as exc:
                    errors.append(f"{identifier}: invalid runnable verification {reference}: {exc}")
                    detail["check_ids"] = []
            else:
                detail.update(check_ids=[], supplementary=True)
            mapped.append(detail)
        if not any(row["check_ids"] for row in mapped):
            errors.append(f"{identifier}: no runnable verification mapped to a declared stage")
        rows.append({"id": identifier, "obligation": obligation, "metadata_state": capability.get("state"),
                     "verification": mapped, "runnable_check_ids": sorted({c for row in mapped for c in row["check_ids"]})})
    required = set(registry.continuity["targets"]["product"]["required_ids"])
    missing = sorted(required - covered)
    errors.extend("required obligation has no capability mapping: " + item for item in missing)
    return {"status": "failed" if errors else "pass", "errors": errors, "capabilities": rows,
            "required_obligation_count": len(required), "mapped_required_obligations": sorted(required & covered),
            "verification_executed": False, "program_completion_authorized": False, "evidence_authenticated": False,
            "note": "Traceability and runnable entry points only; independent signed acceptance is required separately."}


def measured(operation, repetitions, warmups, budget_ms=None):
    for _ in range(warmups):
        operation()
    values = []
    for _ in range(repetitions):
        started = time.perf_counter()
        operation()
        values.append((time.perf_counter() - started) * 1000)
    p95 = sorted(values)[math.ceil(.95 * len(values)) - 1]
    return {"repetitions": repetitions, "warmups": warmups, "samples_ms": values,
            "min_ms": min(values), "median_ms": statistics.median(values), "p95_ms": p95,
            "max_ms": max(values), "p95_method": "nearest-rank ceil(0.95*n)", "budget_ms": budget_ms,
            "status": "measured" if budget_ms is None else "pass" if p95 <= budget_ms else "failed"}


def benchmark(root, repetitions=20, warmups=2, tokenizer="tiktoken:cl100k_base"):
    root = Path(root).resolve()
    require(type(repetitions) is int and 5 <= repetitions <= 200, "repetitions must be between 5 and 200")
    require(type(warmups) is int and 0 <= warmups <= 10, "warmups must be between 0 and 10")
    before = source_snapshot(root)
    registry = Registry(root)
    target = read_json(root / "governance/development-target.json")
    budgets = target["performance_budgets"]
    for key in ("context_fixture_p95_ms", "reconcile_fixture_p95_ms", "host_tick_fixture_p95_ms", "declared_pr_stage_seconds"):
        require(type(budgets.get(key)) in {int, float} and math.isfinite(budgets[key]) and budgets[key] > 0,
                "invalid declared performance budget: " + key)
    inventory = validate_inventory(root, target, registry)
    setup_started = time.perf_counter()
    counter, tokenizer_info = token_counter(tokenizer)
    tokenizer_setup_ms = (time.perf_counter() - setup_started) * 1000
    now = datetime.now(timezone.utc).isoformat()
    task = {"schema_version": 1, "id": "BENCH-CONTEXT", "goal": "Validate XDG continuation and verification",
            "base_revision": before["revision"], "revision": before["revision"], "snapshot": registry.snapshot,
            "target_id": "product", "actor": "benchmark-worker", "role": "worker", "risk_profile": "standard",
            "paths": ["devgov/core.py"], "requirement_ids": ["CON-001", "CON-004"],
            "check_ids": list(registry.project["checks"]), "authorization_ref": "read-only-performance-fixture"}
    packet = build_packet(registry, task, 32000, tokenizer)
    exact_count = counter(canonical(packet["payload"]).decode("utf-8"))
    require(exact_count == packet["token_count"] and packet["tokenizer"]["exact"] is True, "context token count is not exact")
    recall = benchmark_context(registry, [{"id": "continuity-runtime", "paths": ["devgov/core.py"], "ids": ["CON-001", "CON-004"],
        "expected_ids": ["ADR-002", "POL-001", "POL-002", "POL-007", "CON-001", "CON-002", "CON-004"]}], tokenizer)
    metrics = {
        "context_packet": measured(lambda: build_packet(registry, task, 32000, tokenizer), repetitions, warmups, budgets["context_fixture_p95_ms"]),
        "reconcile": measured(lambda: reconcile(registry, "product", before["revision"], now), repetitions, warmups, budgets["reconcile_fixture_p95_ms"]),
    }
    with tempfile.TemporaryDirectory(prefix="xdg-control-benchmark-") as temporary:
        with LocalHost(registry, Path(temporary) / "host.sqlite3", project_id=registry.project.get("id", "xdg")) as host:
            host.initialize("product", before["revision"], ["benchmark-worker"])
            metrics["host_sync"] = measured(lambda: host.sync("product"), repetitions, warmups)
            metrics["host_status"] = measured(lambda: host.status("product"), repetitions, warmups)
            def tick():
                result = host.run_once("product", {})
                require(result["executed"] is False and not result["target"]["program_completion_authorized"], "benchmark must not dispatch or accept work")
            metrics["host_tick"] = measured(tick, repetitions, warmups, budgets["host_tick_fixture_p95_ms"])
    after = source_snapshot(root)
    unchanged = all(before[key] == after[key] for key in ("revision", "source_sha256"))
    stage_budget = registry.plan("pr")["budget_s"]
    declaration = {"configured_seconds": stage_budget, "maximum_seconds": budgets["declared_pr_stage_seconds"],
                   "status": "pass" if stage_budget <= budgets["declared_pr_stage_seconds"] else "failed",
                   "measurement": "configuration check only; actual execution duration is in the verify stage receipt"}
    passed = unchanged and inventory["status"] == "pass" and recall["status"] == "pass" and declaration["status"] == "pass" and all(m["status"] != "failed" for m in metrics.values())
    return {"schema_version": 1, "kind": "product_performance_evidence", "status": "pass" if passed else "failed",
            "observed_at": now, "root": str(root), "implementation_root": str(SOURCE_ROOT),
            "snapshot": registry.snapshot, "source_before": before, "source_after": after, "source_unchanged": unchanged,
            "environment": {"python": platform.python_version(), "platform": platform.platform(), "processor": platform.processor()},
            "budget_source": "governance/development-target.json#/performance_budgets", "budgets": budgets,
            "metrics": metrics, "tokenizer": tokenizer_info, "tokenizer_initialization_ms": tokenizer_setup_ms,
            "context_tokens": exact_count, "context_payload_bytes": packet["payload_bytes"], "retrieval": recall,
            "inventory": inventory, "declared_pr_stage": declaration,
            "program_completion_authorized": False, "evidence_authenticated": False,
            "scope": "Warm local self-repository fixture; host tick performs reconciliation with no execution profile. No model, API, network latency or general scalability claim."}


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=str(SOURCE_ROOT))
    parser.add_argument("--output", default=".evidence/product-benchmark.json")
    parser.add_argument("--repetitions", type=int, default=20)
    parser.add_argument("--warmups", type=int, default=2)
    parser.add_argument("--tokenizer", default="tiktoken:cl100k_base")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    path = Path(args.output)
    if not path.is_absolute():
        path = root / path
    _output_base(root, path.resolve().parent)
    started = time.perf_counter()
    try:
        result = benchmark(root, args.repetitions, args.warmups, args.tokenizer)
        result["duration_s"] = time.perf_counter() - started
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
        result = {"schema_version": 1, "status": "failed", "error": str(exc), "root": str(root),
                  "program_completion_authorized": False, "evidence_authenticated": False}
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(canonical(result) + b"\n")
    temporary.replace(path)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
