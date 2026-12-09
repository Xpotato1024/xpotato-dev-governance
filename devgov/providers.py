"""Bounded command and OpenAI-compatible HTTP transports for explicit profiles.

Credential values never enter the returned observation. This adapter invokes
trusted host configuration; it is not an execution sandbox or agent tool loop.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from urllib import error, parse, request as http

from .core import canonical, require
from .models import number, profile_digest, validate_profile


MAX_BYTES = 1024 * 1024
BASE_ENV = {"PATH", "HOME", "USER", "LOGNAME", "TMPDIR", "TEMP", "TMP", "LANG", "LC_ALL",
            "SYSTEMROOT", "USERPROFILE", "APPDATA", "LOCALAPPDATA"}


class _NoRedirect(http.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _redact(value, secrets):
    for secret in secrets:
        if secret:
            value = value.replace(secret, "[redacted]")
    return value


def _endpoint(transport, path):
    base = transport.get("base_url")
    require(isinstance(base, str), "API base_url required")
    parsed = parse.urlsplit(base)
    require(parsed.scheme in {"http", "https"} and parsed.hostname and not parsed.username
            and not parsed.password and not parsed.query and not parsed.fragment, "invalid API base URL")
    require(parsed.scheme == "https" or parsed.hostname in {"localhost", "127.0.0.1", "::1"}
            or transport.get("allow_insecure_http") is True,
            "non-loopback HTTP requires explicit allow_insecure_http")
    return base.rstrip("/") + path


def _headers(transport):
    headers, secrets = {"Content-Type": "application/json", "Accept": "application/json"}, []
    name = transport.get("api_key_env")
    if name is not None:
        require(isinstance(name, str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name), "invalid credential environment name")
        key = os.environ.get(name)
        require(bool(key), "configured credential is unavailable")
        headers["Authorization"] = "Bearer " + key
        secrets.append(key)
    return headers, secrets


def _messages(value):
    require(isinstance(value, list) and value, "messages required")
    require(all(isinstance(m, dict) and m.get("role") in {"system", "user", "assistant"}
                and isinstance(m.get("content"), str) for m in value), "text messages required")
    return [{"role": m["role"], "content": m["content"]} for m in value]


def _command(profile, payload, cwd, timeout, limit, host_process_group=None):
    require(os.name == "posix", "command transport requires POSIX (Linux, macOS or WSL)")
    transport = profile["transport"]
    argv = transport.get("argv")
    require(isinstance(argv, list) and argv and all(isinstance(v, str) and v for v in argv), "command argv required")
    substitutions = {"{model_id}": profile["model_id"], "{reasoning_effort}": profile["reasoning_effort"]}
    argv = [substitutions.get(value, value) for value in argv]
    inherit = transport.get("inherit_env", [])
    require(isinstance(inherit, list) and all(isinstance(x, str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", x) for x in inherit), "invalid environment allowlist")
    env = {name: os.environ[name] for name in BASE_ENV | set(inherit) if name in os.environ}
    secrets = [env[name] for name in inherit if name in env]
    input_format = transport.get("input_format", "json")
    require(input_format in {"json", "text"}, "unknown command input format")
    data = canonical(payload) + b"\n" if input_format == "json" else (
        "\n\n".join(f"{m['role']}:\n{m['content']}" for m in payload["messages"]) + "\n").encode("utf-8")
    captured = {"stdout": bytearray(), "stderr": bytearray()}
    reason, process = None, None
    if host_process_group is not None:
        require(type(host_process_group) is int and host_process_group == os.getpid() == os.getpgrp(),
                "host process group requires a dedicated command leader")
    with tempfile.TemporaryFile() as stdin:
        stdin.write(data)
        stdin.seek(0)
        try:
            process = subprocess.Popen(argv, cwd=cwd, stdin=stdin, stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE, env=env, shell=False,
                                       start_new_session=host_process_group is None)
        except OSError:
            return {"status": "error", "reason": "command_start_failed", "retryable": False}
        deadline, cleanup_deadline = time.monotonic() + timeout, None
        def kill():
            try:
                # A host wrapper is already a dedicated process-group leader.
                # Killing that group on timeout also terminates the wrapper;
                # the outer host records the failed/uncertain operation. This
                # prevents a shorter outer deadline from orphaning inference.
                os.killpg(host_process_group if host_process_group is not None else process.pid, signal.SIGKILL)
                return True
            except ProcessLookupError:
                return False
        try:
            with selectors.DefaultSelector() as selector:
                for name, pipe in (("stdout", process.stdout), ("stderr", process.stderr)):
                    os.set_blocking(pipe.fileno(), False)
                    selector.register(pipe, selectors.EVENT_READ, name)
                while selector.get_map() or process.poll() is None:
                    if reason is None and time.monotonic() >= deadline:
                        reason, cleanup_deadline = "timeout", time.monotonic() + 1
                        kill()
                    if cleanup_deadline is not None and time.monotonic() >= cleanup_deadline:
                        break
                    for key, _ in selector.select(.02):
                        chunk = os.read(key.fileobj.fileno(), 65536)
                        if not chunk:
                            selector.unregister(key.fileobj)
                            continue
                        destination = captured[key.data]
                        remaining = limit - len(destination)
                        destination.extend(chunk[:max(0, remaining)])
                        if len(chunk) > remaining and reason is None:
                            reason, cleanup_deadline = "output_limit", time.monotonic() + 1
                            kill()
                process.wait(timeout=1)
                if host_process_group is None and kill() and reason is None:
                    reason = "lingering_processes"
        except BaseException:
            kill()
            process.wait(timeout=1)
            raise
        finally:
            process.stdout.close()
            process.stderr.close()
    metadata = {"exit_code": process.returncode,
                "stdout_sha256": hashlib.sha256(captured["stdout"]).hexdigest(),
                "stderr_sha256": hashlib.sha256(captured["stderr"]).hexdigest()}
    if reason is not None or process.returncode != 0:
        return {"status": "error", "reason": reason or "command_failed", "retryable": reason == "timeout", **metadata}
    text = _redact(captured["stdout"].decode("utf-8", errors="replace"), secrets).strip()
    if not text:
        return {"status": "error", "reason": "empty_response", "retryable": False, **metadata}
    return {"status": "ok", "text": text, "usage": {}, **metadata}


def _http(profile, payload, timeout, limit):
    transport = profile["transport"]
    endpoint = _endpoint(transport, "/chat/completions")
    headers, secrets = _headers(transport)
    parameters = transport.get("parameters", {})
    require(isinstance(parameters, dict) and not ({"model", "messages", "stream"} & set(parameters)), "reserved API parameters")
    body = {**parameters, "model": profile["model_id"], "messages": payload["messages"], "stream": False}
    if "max_tokens" in payload:
        body["max_tokens"] = payload["max_tokens"]
    if transport.get("send_reasoning_effort") is True:
        body["reasoning_effort"] = profile["reasoning_effort"]
    req = http.Request(endpoint, data=canonical(body), headers=headers, method="POST")
    try:
        with http.build_opener(_NoRedirect).open(req, timeout=timeout) as response:
            raw = response.read(limit + 1)
            if len(raw) > limit:
                return {"status": "error", "reason": "output_limit", "retryable": False}
        decoded = json.loads(raw)
        choice = decoded["choices"][0]
        finish = choice.get("finish_reason")
        text = choice["message"].get("content")
        if finish != "stop" or not isinstance(text, str) or not text.strip():
            return {"status": "error", "reason": "incomplete_response", "finish_reason": finish,
                    "retryable": False}
        accepted_models = transport.get("accepted_response_model_ids", [profile["model_id"]])
        if decoded.get("model") not in accepted_models:
            return {"status": "error", "reason": "provider_model_mismatch", "retryable": False}
        usage = decoded.get("usage", {})
        if not isinstance(usage, dict):
            usage = {}
        safe_usage = {name: value for name, value in usage.items()
                      if name in {"prompt_tokens", "completion_tokens", "total_tokens"}
                      and type(value) is int and value >= 0}
        return {"status": "ok", "text": _redact(text, secrets), "usage": safe_usage,
                "provider_model": _redact(decoded["model"], secrets) if isinstance(decoded.get("model"), str) else None,
                "response_sha256": hashlib.sha256(raw).hexdigest()}
    except error.HTTPError as exc:
        return {"status": "error", "reason": "http_error", "http_status": exc.code,
                "retryable": exc.code == 429 or exc.code >= 500}
    except (error.URLError, TimeoutError, OSError):
        return {"status": "error", "reason": "transport_error", "retryable": True}
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        return {"status": "error", "reason": "invalid_response", "retryable": False}


def _bounded_http(profile, payload, cwd, timeout, limit, operation="invoke", host_process_group=None):
    # Socket timeouts alone are not a wall-clock bound: a server can trickle
    # bytes indefinitely. Run the HTTP exchange inside the same process-group
    # deadline used by command profiles, including connect/read and JSON parse.
    transport = profile["transport"]
    _endpoint(transport, "/chat/completions")
    _headers(transport)  # Validate the selected credential before starting.
    module_root = str(Path(__file__).resolve().parents[1])
    code = ("import json,sys; sys.path.insert(0," + repr(module_root) + "); "
            "from devgov.providers import _http,_probe_http; x=json.load(sys.stdin); "
            "v=_probe_http(x['profile']) if x['operation']=='probe' else _http(x['profile'],x['payload'],x['timeout'],x['limit']); "
            "print(json.dumps(v,ensure_ascii=False))")
    worker = {**profile, "transport": {"type": "command", "argv": [sys.executable, "-c", code],
               "inherit_env": [transport["api_key_env"]] if transport.get("api_key_env") else []}}
    exchange = _command(worker, {"profile": profile, "payload": payload, "timeout": timeout, "limit": limit, "operation": operation},
                        cwd, timeout, 2 * limit + 4096, host_process_group)
    if exchange["status"] != "ok":
        return {"status": "error", "reason": "transport_" + exchange["reason"], "retryable": False,
                "outcome_unknown": exchange["reason"] in {"timeout", "lingering_processes"}}
    try:
        value = json.loads(exchange["text"])
        require(isinstance(value, dict) and value.get("status") in {"ok", "error"}, "invalid transport worker result")
        return value
    except (ValueError, TypeError):
        return {"status": "error", "reason": "invalid_transport_result", "retryable": False}


def _probe_http(profile):
    transport = profile["transport"]
    endpoint = _endpoint(transport, "/models")
    try:
        headers, _ = _headers(transport)
        with http.build_opener(_NoRedirect).open(http.Request(endpoint, headers=headers), timeout=10) as response:
            raw = response.read(MAX_BYTES + 1)
        require(len(raw) <= MAX_BYTES, "model listing too large")
        models = json.loads(raw)["data"]
        require(isinstance(models, list), "invalid model listing")
        available = any(isinstance(row, dict) and row.get("id") == profile["model_id"] for row in models)
        return {"status": "ok", "available": available, "reason": "model_listed" if available else "model_not_listed"}
    except (ValueError, KeyError, TypeError, error.URLError, TimeoutError, OSError):
        return {"status": "error", "available": False, "reason": "probe_failed"}


def run_profile(profile, request, cwd=None, timeout_s=None, *, host_process_group=None):
    """Run one explicit profile; no model selection, retries or authority changes."""
    digest = profile_digest(profile)
    require(isinstance(request, dict), "request must be an object")
    payload = {"messages": _messages(request.get("messages"))}
    token_cap = profile.get("max_output_tokens", 4096)
    require(type(token_cap) is int and token_cap > 0, "invalid profile output token limit")
    parameters = profile["transport"].get("parameters", {})
    require(isinstance(parameters, dict), "invalid API parameters")
    parameter_cap = parameters.get("max_tokens", token_cap)
    require(type(parameter_cap) is int and 0 < parameter_cap <= token_cap, "parameter output token limit exceeds profile")
    maximum = request.get("max_tokens", parameter_cap)
    require(type(maximum) is int and 0 < maximum <= token_cap, "output token limit exceeds profile")
    payload["max_tokens"] = maximum
    timeout = number(timeout_s if timeout_s is not None else profile.get("timeout_s", 120), "transport timeout", .001, 3600)
    limit = profile.get("max_output_bytes", MAX_BYTES)
    require(type(limit) is int and 0 < limit <= 16 * MAX_BYTES, "invalid output byte budget")
    require(len(canonical(payload)) <= profile.get("max_input_bytes", 4 * MAX_BYTES), "input byte budget exceeded")
    started = time.monotonic()
    kind = profile["transport"].get("type")
    if kind == "command":
        result = _command(profile, payload, Path(cwd).resolve() if cwd is not None else Path.cwd(), timeout, limit,
                          host_process_group)
    elif kind == "openai_compatible":
        require(not ({"model", "messages", "stream", "max_completion_tokens"} & set(parameters)), "reserved API parameters")
        accepted = profile["transport"].get("accepted_response_model_ids", [profile["model_id"]])
        require(isinstance(accepted, list) and accepted and all(isinstance(v, str) and v for v in accepted)
                and len(set(accepted)) == len(accepted), "invalid accepted response model IDs")
        result = _bounded_http(profile, payload, Path(cwd).resolve() if cwd is not None else Path.cwd(), timeout, limit,
                               host_process_group=host_process_group)
    else:
        raise ValueError("unsupported transport; use command or openai_compatible")
    if "cost_per_call" in profile:
        result["cost"] = number(profile["cost_per_call"], "explicit per-call cost estimate")
        result["cost_basis"] = "configured_per_call_estimate"
    elif "price_per_million_input_tokens" in profile and "price_per_million_output_tokens" in profile:
        usage = result.get("usage", {})
        if "prompt_tokens" in usage and "completion_tokens" in usage:
            result["cost"] = (usage["prompt_tokens"] * number(profile["price_per_million_input_tokens"], "input price")
                              + usage["completion_tokens"] * number(profile["price_per_million_output_tokens"], "output price")) / 1000000
            result["cost_basis"] = "provider_usage_times_configured_price"
    result.update(profile_id=profile["id"], profile_digest=digest,
                  duration_s=time.monotonic() - started, cost_unit=profile.get("cost_unit", "USD"), permission_granted=False)
    return result


def probe_profile(profile, now=None, valid_for_s=300):
    """Observe executable/API model availability without generating model output."""
    digest = profile_digest(profile)
    clock = datetime.now(timezone.utc) if now is None else datetime.fromisoformat(now.replace("Z", "+00:00"))
    require(clock.tzinfo is not None, "probe time requires timezone")
    number(valid_for_s, "probe validity", 1, 3600)
    transport = profile["transport"]
    available, reason = False, "unsupported_transport"
    if transport.get("type") == "command":
        argv = transport.get("argv")
        require(isinstance(argv, list) and argv and isinstance(argv[0], str), "command argv required")
        available = shutil.which(argv[0]) is not None
        reason = "executable_present_auth_not_probed" if available else "executable_missing"
    elif transport.get("type") == "openai_compatible":
        try:
            value = _bounded_http(profile, {}, Path.cwd(), 10, MAX_BYTES, operation="probe")
            available, reason = value.get("available", False), value["reason"]
        except ValueError:
            reason = "probe_failed"
    return {"profile_id": profile["id"], "profile_digest": digest, "available": available,
            "observed_at": clock.astimezone(timezone.utc).isoformat(),
            "expires_at": (clock + timedelta(seconds=valid_for_s)).astimezone(timezone.utc).isoformat(),
            "active_count": 0, "queue_delay_s": 0, "reason": reason}
