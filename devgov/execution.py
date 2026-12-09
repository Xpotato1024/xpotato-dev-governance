"""Qualified model routing connected to the durable host's command boundary.

The resolver belongs to the host and sees its trust authority. Worker bundles
contain selected profiles and task inputs, never signing keys or a trust path.
Provider output remains untrusted evidence for a separate reviewer.
"""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import sys
import tempfile

from .core import canonical, read_json, require
from .continuity import instant
from .context import token_counter
from .models import choose_profile, profile_digest
from .providers import probe_profile, run_profile
from .verification import source_snapshot


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def _outside(path, root, label):
    path = Path(path).expanduser().resolve()
    require(not path.is_relative_to(Path(root).resolve()), f"{label} must be outside the candidate checkout")
    return path


class QualifiedProfileResolver:
    """A profile_resolver(work, state, now) callback for LocalHost.

    config contains phases, profiles, signed evaluations and fresh availability.
    A config_path is reread on each call so host configuration can be refreshed
    without restarting a controller. Dict inputs are already host-selected data.
    """

    def __init__(self, registry, config, authority, *, config_path=None, execution_dir=None):
        self.registry, self.authority = registry, authority
        self.config = deepcopy(config)
        self.config_path = _outside(config_path, registry.root, "routing config") if config_path else None
        base = execution_dir or (Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state"))
                                 / "xdg" / "model-execution" / digest(str(Path(registry.root).resolve()))[:20])
        self.execution_dir = _outside(base, registry.root, "model execution state")
        require(callable(getattr(authority, "verify_receipt", None)), "authenticated model evaluation verifier required")
        self.last_decision = None
        self.decisions = {}

    def _load(self):
        config = read_json(self.config_path) if self.config_path else deepcopy(self.config)
        require(isinstance(config, dict) and type(config.get("schema_version")) is int
                and config["schema_version"] == 1, "routing configuration schema")
        require(isinstance(config.get("phases"), dict), "routing phase configuration required")
        for key in ("profiles", "evaluations", "availability"):
            require(isinstance(config.get(key), list), "routing " + key + " must be an array")
        return config

    def __call__(self, work, state, now):
        try:
            return self.resolve(work, state, now)
        except (ValueError, KeyError, TypeError, OSError) as exc:
            self.last_decision = {"status": "blocked", "reason": str(exc), "permission_granted": False}
            self.decisions[work.get("work_id", "unknown")] = self.last_decision
            return None

    def resolve(self, work, state, now):
        clock = instant(now)
        config = self._load()
        phase = config["phases"].get(work["phase"])
        require(isinstance(phase, dict), "missing routing phase")
        is_model = (phase.get("execution_kind") == "model" or
                    any(phase.get(key) is not None for key in ("model", "model_id", "model_request")) or
                    phase.get("task_class", "D0") != "D0")
        if not is_model:
            return deepcopy(phase)
        require(work["phase"] != "completion", "model output cannot serve as a release authority")
        require(state.get("snapshot") == self.registry.snapshot, "stale routing policy snapshot")
        require(work["revision"] == state.get("revision") and work["snapshot"] == state["snapshot"],
                "stale work routing binding")
        source = source_snapshot(self.registry.root)
        require(source["revision"] == state["revision"], "routing candidate revision changed; rebase the target")
        request = deepcopy(phase.get("model_request"))
        require(isinstance(request, dict), "model_request is required for model execution")
        role = "independent_reviewer" if work["phase"] in {"review", "audit"} else "orchestrator" if work["phase"] == "investigate" else "worker"
        require(request.get("role", role) == role, "model request role conflicts with work phase")
        obligation = next((row for row in self.registry.continuity["obligations"] if row["id"] == work["subject"]), None)
        audit = next((row for row in self.registry.continuity["audits"] if row["id"] == work["subject"]), None)
        finding = next((row for row in state["findings"] if row["id"] == work["subject"]), None)
        records = phase.get("record_ids", obligation["record_ids"] if obligation else ["POL-001", "POL-007"])
        paths = phase.get("paths")
        require(isinstance(paths, list) and paths, "model execution needs an explicit path scope")
        context = self.registry.context(paths, records, 64 * 1024 * 1024)
        source_limit = phase.get("max_source_bytes", 1024 * 1024)
        require(type(source_limit) is int and 0 < source_limit <= 16 * 1024 * 1024, "invalid scoped source byte limit")
        source_inputs, source_bytes = [], 0
        for relative in paths:
            path = Path(self.registry.root) / relative
            require(path.resolve().is_relative_to(Path(self.registry.root).resolve()), "scoped source escapes candidate")
            if not path.exists():
                source_inputs.append({"path": relative, "exists": False})
                continue
            require(path.is_file() and not path.is_symlink(), "model paths must name concrete regular files")
            require(source_bytes + path.stat().st_size <= source_limit, "scoped source byte overflow; partition the task")
            raw = path.read_bytes()
            source_bytes += len(raw)
            require(source_bytes <= source_limit, "scoped source changed or overflowed while reading")
            source_inputs.append({"path": relative, "exists": True, "sha256": hashlib.sha256(raw).hexdigest(),
                                  "text": raw.decode("utf-8")})
        subject = {"phase": work["phase"], "kind": work["kind"], "id": work["subject"],
                   "revision": state["revision"], "target_id": state["target_id"],
                   "paths": paths, "obligation": obligation, "audit": audit, "finding": finding,
                   "source_sha256": source["source_sha256"], "source_files": source_inputs, "governance": context}
        system = ("Perform the bounded work described in the task. Respect its canonical governance and path scope. "
                  "Your output and process exit are implementation observations; neither accepts an obligation nor finishes the target. "
                  "Return the requested artifact or review findings. Do not issue or fabricate acceptance signatures.")
        messages = [{"role": "system", "content": system}, {"role": "user", "content": canonical(subject).decode()}]
        if phase.get("instructions"):
            require(isinstance(phase["instructions"], str), "phase instructions must be text")
            messages.append({"role": "user", "content": phase["instructions"]})
        counter, tokenizer = token_counter(request.get("tokenizer", "tiktoken:cl100k_base"))
        output_tokens = phase.get("max_output_tokens", 1024)
        framing = request.get("framing_reserve_tokens", 256)
        require(type(output_tokens) is int and output_tokens > 0 and type(framing) is int and framing >= 0,
                "invalid model context/output reserve")
        actual_tokens = counter(canonical(messages).decode())
        reserved = request.get("context_tokens", 0)
        require(type(reserved) is int and reserved >= 0, "invalid reserved context")
        request.update(target_id=state["target_id"], revision=state["revision"], snapshot=state["snapshot"], role=role,
                       implementers=state["implementers"], context_tokens=max(reserved, actual_tokens + output_tokens + framing),
                       output_tokens=output_tokens, input_bytes=len(canonical({"messages": messages, "max_tokens": output_tokens})))
        availability = config["availability"]
        if config.get("probe_availability") is True:
            availability = [probe_profile(p, now) for p in config["profiles"]]
        decision = choose_profile(request, config["profiles"], config["evaluations"], availability,
                                  now, self.authority.verify_receipt)
        self.last_decision = decision
        self.decisions[work["work_id"]] = decision
        if decision["status"] != "selected":
            return None
        profiles = {p["id"]: p for p in config["profiles"]}
        selected = profiles[decision["selected_profile_id"]]
        require(output_tokens <= selected.get("max_output_tokens", 4096), "phase output exceeds selected profile cap")
        choices = [choice for choice in decision["qualified_candidates"]
                   if profiles[choice["profile_id"]]["actor"] == selected["actor"]
                   and output_tokens <= profiles[choice["profile_id"]].get("max_output_tokens", 4096)]
        # A fallback inside one claim must preserve the execution principal.
        # Changing actor requires a new authorized host claim.
        expiry = []
        availability_by_id = {a["profile_id"]: a for a in availability}
        for choice in choices:
            expiry.append(instant(choice["expires_at"]))
            expiry.append(instant(availability_by_id[choice["profile_id"]]["expires_at"]))
            signed = [e for e in config["evaluations"] if isinstance(e, dict)
                      and isinstance(e.get("payload"), dict)
                      and e["payload"].get("id") == choice["evaluation_id"]
                      and e["payload"].get("profile_digest") == choice["profile_digest"]]
            require(signed, "selected evaluation envelope missing")
            expiry.append(min(instant(e["expires_at"]) for e in signed))
        expires = min(expiry)
        require(expires > clock, "routing proof expired")
        binding = {key: state[key] for key in ("target_id", "revision", "snapshot")}
        require(source_snapshot(self.registry.root)["source_sha256"] == source["source_sha256"],
                "candidate changed during model selection")
        bundle = {"schema_version": 1, "work_id": work["work_id"], "phase": work["phase"],
                  "binding": binding, "candidate_root": str(Path(self.registry.root).resolve()),
                  "source_sha256": source["source_sha256"],
                  "request": {"messages": messages, "max_tokens": output_tokens},
                  "task": request, "profiles": [profiles[c["profile_id"]] for c in choices],
                  "qualified": choices, "actor": selected["actor"], "issued_at": now,
                  "expires_at": expires.isoformat(), "tokenizer": tokenizer,
                  "serialized_input_tokens": actual_tokens, "framing_reserve_tokens": framing,
                  "max_total_cost": request.get("max_cost", 1000000)}
        selection_hash = digest(bundle)
        self.execution_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        path = Path(tempfile.mkdtemp(prefix="selection-", dir=self.execution_dir)) / "selected.json"
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(canonical(bundle) + b"\n")
            stream.flush()
            os.fsync(stream.fileno())
        model_binding = {"selection_sha256": selection_hash, "profile_id": selected["id"],
                         "profile_digest": profile_digest(selected), "evaluation_id": choices[0]["evaluation_id"],
                         "fallback_profile_ids": [c["profile_id"] for c in choices[1:]],
                         "expires_at": bundle["expires_at"]}
        remaining = (expires - clock).total_seconds()
        timeout = min(phase.get("timeout_s", 120), selected.get("timeout_s", 120), remaining)
        require(timeout > 0, "routing deadline exhausted")
        return {**deepcopy(phase), "execution_kind": "qualified_model", "actor": selected["actor"],
                "argv": [sys.executable, "-m", "devgov.execution", "--selected", str(path), "--task", "{task_file}"],
                "timeout_s": timeout,
                "max_concurrency": min(profiles[c["profile_id"]].get("max_concurrency", 1) for c in choices),
                "model_binding": model_binding, "record_ids": records, "paths": paths,
                "source_sha256": source["source_sha256"],
                "idempotent": False}


def execute_selected(selected_path, task_path, *, now=None, cwd=None, host_process_group=None):
    """Execute an already authenticated host selection without access to keys."""
    bundle, task = read_json(Path(selected_path)), read_json(Path(task_path))
    clock = instant(now or datetime.now(timezone.utc).isoformat())
    require(isinstance(bundle, dict) and bundle.get("schema_version") == 1, "selected execution schema")
    require(isinstance(task, dict) and isinstance(task.get("claim"), dict), "host task claim required")
    claim, authorization = task["claim"], task.get("authorization", {})
    binding = authorization.get("model_binding", {})
    require(binding.get("selection_sha256") == digest(bundle), "selected execution bundle was changed")
    require(claim.get("work_id") == bundle["work_id"] and claim.get("phase") == bundle["phase"]
            and claim.get("actor") == bundle["actor"], "selected model claim mismatch")
    require(all(task["state"].get(k) == v for k, v in bundle["binding"].items()), "selected model target changed")
    require(instant(bundle["issued_at"]) <= clock < instant(bundle["expires_at"]), "model qualification or availability expired before execution")
    root = Path(cwd).resolve() if cwd is not None else Path.cwd().resolve()
    require(str(root) == bundle["candidate_root"], "selected model execution root mismatch")
    require(task.get("source_sha256") == authorization.get("source_sha256") == bundle["source_sha256"]
            == source_snapshot(root)["source_sha256"], "selected model source changed before execution")
    profiles, choices = bundle["profiles"], bundle["qualified"]
    require(profiles and len(profiles) == len(choices), "selected profiles missing")
    spent, attempts = 0, []
    for profile, choice in zip(profiles, choices):
        require(profile_digest(profile) == choice["profile_digest"] and profile["actor"] == bundle["actor"],
                "selected model identity changed")
        remaining = (instant(bundle["expires_at"]) - datetime.now(timezone.utc)).total_seconds()
        require(remaining > 0, "model qualification expired")
        if spent + choice["cost"] > bundle["max_total_cost"]:
            return {"status": "error", "reason": "fallback_budget_exhausted", "attempts": attempts,
                    "permission_granted": False}
        observation = run_profile(profile, bundle["request"], cwd=root,
                                  timeout_s=min(profile.get("timeout_s", 120), remaining),
                                  host_process_group=host_process_group)
        spent += observation.get("cost", choice["cost"])
        attempts.append({"profile_id": profile["id"], "profile_digest": choice["profile_digest"],
                         "evaluation_id": choice["evaluation_id"], "observation": observation})
        if observation["status"] == "ok":
            artifact = Path(task_path).resolve().parent / "model-output.json"
            artifact.write_bytes(canonical({"schema_version": 1, "kind": "model_output",
                "work_id": bundle["work_id"], "binding": bundle["binding"], "model_binding": binding,
                "actual_profile_id": profile["id"], "attempts": attempts,
                "text": observation["text"], "independent_acceptance": False}) + b"\n")
            return {"status": "ok", "artifact_path": str(artifact), "artifact_sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
                    "profile_id": profile["id"], "model_binding": binding, "attempt_count": len(attempts),
                    "independent_acceptance": False, "permission_granted": False}
        safe = observation.get("reason") == "command_start_failed" or (
            observation.get("reason") == "http_error" and observation.get("http_status") == 429)
        if not safe or observation.get("outcome_unknown"):
            return {"status": "error", "reason": "provider_execution_failed", "attempts": attempts,
                    "outcome_unknown": observation.get("outcome_unknown", False), "permission_granted": False}
    return {"status": "error", "reason": "qualified_fallbacks_exhausted", "attempts": attempts, "permission_granted": False}


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(prog="xdg-model-worker")
    parser.add_argument("--selected", required=True)
    parser.add_argument("--task", required=True)
    args = parser.parse_args(argv)
    try:
        result = execute_selected(args.selected, args.task, host_process_group=os.getpid())
        sys.stdout.buffer.write(canonical(result) + b"\n")
        return 0 if result["status"] == "ok" else 1
    except (ValueError, KeyError, TypeError, OSError) as exc:
        print("xdg-model-worker: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
