"""Revision-bound, content-addressed context packets with exact tokenizer budgets."""
from copy import deepcopy
import hashlib
from importlib import metadata
import json
from pathlib import Path, PurePosixPath
import subprocess
import time

from .core import canonical, read_json, require


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def token_counter(identifier):
    """Count only serialized payload tokens; provider chat overhead is separate."""
    require(isinstance(identifier, str) and identifier, "tokenizer is required")
    if identifier.startswith("tiktoken:"):
        from .tokenizer import exact_encoding
        encoding, identity = exact_encoding(identifier.split(":", 1)[1])
        return (lambda text: len(encoding.encode(text, disallowed_special=()))), {
            "id": identifier, "implementation": "tiktoken",
            "version": metadata.version("tiktoken"), "exact": True,
            **identity,
            "scope": "canonical payload text; reserve provider framing and output separately",
        }
    if identifier.startswith("tokenizers-file:"):
        path = Path(identifier.split(":", 1)[1]).resolve()
        try:
            from tokenizers import Tokenizer
        except ImportError as exc:
            raise ValueError("install tokenizers to use a local tokenizer JSON") from exc
        try:
            definition = path.read_bytes()
            tokenizer = Tokenizer.from_str(definition.decode("utf-8"))
        except (OSError, UnicodeError, ValueError):
            raise ValueError("local tokenizer JSON is missing, unreadable or invalid; provide a complete "
                             "compatible file with tokenizers-file:/absolute/tokenizer.json") from None
        except Exception:
            # The optional Rust binding reports invalid tokenizer JSON as a
            # plain Exception. Do not expose raw provider or filesystem traces.
            raise ValueError("local tokenizer JSON is invalid; export a complete tokenizer definition "
                             "for the selected model") from None
        require(getattr(tokenizer.model, "dropout", None) in (None, 0),
                "local tokenizer BPE dropout must be disabled for deterministic counting; "
                "export an inference tokenizer with dropout null or zero")
        # Saved training/inference settings may truncate a perfectly valid
        # tokenizer's output. Counting must see all input before budget checks.
        # Padding is a batching concern; keep post-processing and special tokens.
        tokenizer.no_truncation()
        tokenizer.no_padding()
        counting_options = {"truncation": False, "padding": False, "add_special_tokens": True}
        definition_hash = hashlib.sha256(definition).hexdigest()
        return (lambda text: len(tokenizer.encode(text, add_special_tokens=True).ids)), {
            "id": identifier, "implementation": "tokenizers",
            "version": metadata.version("tokenizers"), "exact": True,
            "definition_sha256": definition_hash,
            "counting_options": counting_options,
            "counting_configuration_sha256": digest({"definition_sha256": definition_hash,
                                                       "counting_options": counting_options}),
            "scope": "canonical payload text; reserve provider framing and output separately",
        }
    raise ValueError("unsupported tokenizer; select an exact tiktoken encoding or tokenizer file")


def validate_task(task, registry):
    require(isinstance(task, dict) and type(task.get("schema_version")) is int
            and task["schema_version"] == 1, "task envelope schema")
    for field in ("id", "goal", "base_revision", "revision", "target_id", "actor"):
        require(isinstance(task.get(field), str) and task[field].strip(), f"task requires {field}")
    require(task.get("snapshot") == registry.snapshot, "stale task policy snapshot")
    require(task["target_id"] in registry.continuity["targets"], "unknown task target")
    require(task.get("role") in {r["id"] for r in registry.framework["roles"]}, "unknown task role")
    require(task.get("risk_profile") in registry.framework["incompleteness"]["profiles"], "unknown risk profile")
    require(isinstance(task.get("paths"), list) and task["paths"], "task paths are required")
    require(isinstance(task.get("requirement_ids"), list) and task["requirement_ids"], "task requirement IDs are required")
    require(isinstance(task.get("authorization_ref"), str) and task["authorization_ref"].strip(), "task authorization reference is required")
    require(isinstance(task.get("check_ids"), list) and task["check_ids"], "task check IDs are required")
    require(set(task["check_ids"]) <= set(registry.project["checks"]), "unknown task check")
    for value in task["paths"]:
        require(isinstance(value, str), "task path must be text")
        path = PurePosixPath(value)
        require(not path.is_absolute() and ".." not in path.parts and value == str(path), "invalid task path")
    return task


def build_packet(registry, task, max_tokens, tokenizer="tiktoken:cl100k_base", previous=None):
    """All normative context is retained or the request fails; no lossy summary."""
    started = time.perf_counter()
    validate_task(task, registry)
    require(type(max_tokens) is int and max_tokens > 0, "positive token budget required")
    selected = registry.context(task["paths"], task["requirement_ids"], limit=64 * 1024 * 1024)
    require(set(selected["checks"]) <= set(task["check_ids"]), "task omitted mandatory affected checks")
    # A task may request additional registered checks beyond the affected scope.
    # Their execution definitions are normative input too, not bare ID labels.
    selected["checks"] = sorted(set(task["check_ids"]))
    selected["check_definitions"] = {key: deepcopy(registry.project["checks"][key])
                                   for key in selected["checks"]}
    payload = {"schema_version": 1, "task": deepcopy(task), "context": selected}
    payload_id = digest(payload)
    counter, tokenizer_info = token_counter(tokenizer)
    encoded = canonical(payload)
    count = counter(encoded.decode("utf-8"))
    require(count <= max_tokens, f"context token overflow: {count} > {max_tokens}; partition the task without dropping required facts")
    chunks = {"record:" + row["id"]: digest(row) for row in selected["records"]}
    chunks.update({"ref:" + ref: digest(value) for ref, value in selected["resolved_refs"].items()})
    chunks.update({"contract:" + key: digest(value) for key, value in selected["resolved_contracts"].items()})
    chunks.update({"check:" + key: digest(value) for key, value in selected["check_definitions"].items()})
    manifest = {"schema_version": 1, "snapshot": registry.snapshot, "revision": task["revision"],
                "task_id": task["id"], "payload_sha256": payload_id, "chunks": chunks}
    delta = None
    if previous is not None:
        require(isinstance(previous, dict) and previous.get("task_id") == task["id"], "context delta task mismatch")
        old = previous.get("chunks")
        require(isinstance(old, dict), "context delta requires a prior manifest")
        delta = {"changed": sorted(k for k in chunks if old.get(k) != chunks[k]),
                 "removed": sorted(set(old) - set(chunks)),
                 "revision_changed": previous.get("revision") != task["revision"],
                 "policy_changed": previous.get("snapshot") != registry.snapshot,
                 "reuse_requires_hash_match": True}
    return {"payload": payload, "manifest": manifest, "delta": delta,
            "tokenizer": tokenizer_info, "token_count": count, "max_tokens": max_tokens,
            "payload_bytes": len(encoded), "retrieval_ms": (time.perf_counter() - started) * 1000,
            "permission_granted": False}


def retrieve_chunk(registry, ref, expected_sha256=None):
    if ref.startswith("record:"):
        key = ref.split(":", 1)[1]
        require(key in registry.records and registry.records[key]["status"] == "active", "unknown active record")
        value = {k: v for k, v in registry.records[key].items() if k not in {"rationale", "supersedes"}}
    elif ref.startswith("ref:"):
        value = registry.resolve_ref(ref.split(":", 1)[1])
    elif ref.startswith("contract:"):
        key = ref.split(":", 1)[1]
        require(key in registry.contracts, "unknown registered contract")
        value = registry.contracts[key]
    elif ref.startswith("check:"):
        key = ref.split(":", 1)[1]
        require(key in registry.project["checks"], "unknown registered check")
        value = registry.project["checks"][key]
    else:
        raise ValueError("chunk requires record:ID, ref:framework#/pointer, contract:ID or check:ID")
    actual = digest(value)
    require(expected_sha256 is None or expected_sha256 == actual, "stale context chunk")
    return {"ref": ref, "sha256": actual, "snapshot": registry.snapshot, "value": value}


def benchmark_context(registry, cases, tokenizer="tiktoken:cl100k_base"):
    """Measure fixture recall and token cost against the actual complete registry."""
    require(isinstance(cases, list) and cases, "context benchmark requires cases")
    counter, info = token_counter(tokenizer)
    baseline = {"framework": registry.framework, "project": registry.project,
                "records": registry.records, "continuity": registry.continuity,
                "contracts": registry.contracts}
    full_count = counter(canonical(baseline).decode("utf-8"))
    rows = []
    for case in cases:
        before = time.perf_counter()
        packet = registry.context(case["paths"], case.get("ids", []), limit=64 * 1024 * 1024)
        found = {r["id"] for r in packet["records"]}
        expected = set(case["expected_ids"])
        require(expected, "benchmark requires an independently declared expected set")
        tokens = counter(canonical(packet).decode("utf-8"))
        rows.append({"id": case["id"], "missing_ids": sorted(expected - found),
                     "recall": len(found & expected) / len(expected), "selected_tokens": tokens,
                     "full_registry_tokens": full_count, "token_ratio": tokens / full_count,
                     "latency_ms": (time.perf_counter() - before) * 1000})
    return {"snapshot": registry.snapshot, "tokenizer": info, "cases": rows,
            "status": "pass" if all(not row["missing_ids"] for row in rows) else "failed"}
