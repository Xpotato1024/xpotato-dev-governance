from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from devgov.providers import probe_profile, run_profile


def profile(transport):
    return {"id": "fixture-profile", "model_id": "fixture-model", "model_version": "fixture-v1",
            "harness_version": "transport-v1", "reasoning_effort": "low", "execution_channel": "api",
            "roles": ["worker"], "task_classes": ["T2"], "capabilities": [],
            "context_tokens": 8192, "actor": "fixture-worker", "transport": transport,
            "cost_per_call": 0, "timeout_s": 3}


REQUEST = {"messages": [{"role": "user", "content": "hello"}], "max_tokens": 30}


@unittest.skipUnless(os.name == "posix", "POSIX command transport")
class CommandProviderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def command(self, source, **changes):
        p = profile({"type": "command", "argv": [sys.executable, "-c", source]})
        p.update(changes)
        return p

    def test_real_command_stdin_and_literal_argv(self):
        p = self.command("import json,sys; x=json.load(sys.stdin); print(x['messages'][0]['content'] + sys.argv[1])")
        p["transport"]["argv"].append("$(touch owned)")
        r = run_profile(p, REQUEST, self.root)
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["text"], "hello$(touch owned)")
        self.assertFalse((self.root / "owned").exists())
        self.assertFalse(r["permission_granted"])

    def test_text_stdin_for_existing_clis(self):
        p = self.command("import sys; print(sys.stdin.read())")
        p["transport"]["input_format"] = "text"
        self.assertEqual(run_profile(p, REQUEST, self.root)["text"], "user:\nhello")

    def test_timeout_failure_and_output_limit_are_not_success(self):
        scenarios = [("import time; time.sleep(10)", {"timeout_s": .05}, "timeout"),
                     ("raise SystemExit(9)", {}, "command_failed"),
                     ("print('x'*10000)", {"max_output_bytes": 128}, "output_limit")]
        for script, changes, reason in scenarios:
            with self.subTest(reason=reason):
                result = run_profile(self.command(script, **changes), REQUEST, self.root)
                self.assertEqual(result["status"], "error")
                self.assertEqual(result["reason"], reason)

    def test_environment_requires_explicit_allowlist_and_redacts_values(self):
        p = self.command("import os; print(os.environ.get('XDG_FIXTURE_SECRET','missing'))")
        with patch.dict(os.environ, {"XDG_FIXTURE_SECRET": "sensitive-fixture-value"}):
            self.assertEqual(run_profile(p, REQUEST, self.root)["text"], "missing")
            p["transport"]["inherit_env"] = ["XDG_FIXTURE_SECRET"]
            result = run_profile(p, REQUEST, self.root)
            self.assertEqual(result["text"], "[redacted]")
            self.assertNotIn("sensitive-fixture-value", json.dumps(result))

    def test_missing_executable_and_probe(self):
        p = profile({"type": "command", "argv": [str(self.root / "missing")]})
        self.assertFalse(probe_profile(p)["available"])
        self.assertEqual(run_profile(p, REQUEST, self.root)["reason"], "command_start_failed")
        p["transport"]["argv"] = [sys.executable, "-c", "print('yes')"]
        self.assertTrue(probe_profile(p)["available"])

    def test_unknown_transport_and_token_overrides_are_rejected(self):
        with self.assertRaises(ValueError):
            run_profile(profile({"type": "unknown"}), REQUEST)
        with self.assertRaisesRegex(ValueError, "output token"):
            run_profile(self.command("print('yes')", max_output_tokens=1), REQUEST)


class ApiProviderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"data": [{"id": "fixture-model"}]}).encode())

            def do_POST(self):
                length = int(self.headers["Content-Length"])
                cls.last_request = json.loads(self.rfile.read(length))
                cls.last_auth = self.headers.get("Authorization")
                self.send_response(cls.status)
                if cls.status == 302:
                    self.send_header("Location", "http://127.0.0.1:1/stolen")
                self.end_headers()
                raw = cls.response if isinstance(cls.response, bytes) else json.dumps(cls.response).encode()
                try:
                    if cls.trickle:
                        for byte in raw:
                            self.wfile.write(bytes([byte]))
                            self.wfile.flush()
                            time.sleep(.03)
                    else:
                        self.wfile.write(raw)
                except (BrokenPipeError, ConnectionResetError):
                    pass
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def setUp(self):
        type(self).status = 200
        type(self).trickle = False
        type(self).response = {"model": "fixture-model", "choices": [{"finish_reason": "stop", "message": {"content": "answer"}}],
                               "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}}
        self.p = profile({"type": "openai_compatible", "base_url": "http://127.0.0.1:" + str(self.server.server_port) + "/v1",
                          "api_key_env": "XDG_FIXTURE_API_KEY", "send_reasoning_effort": True})
        self.patch = patch.dict(os.environ, {"XDG_FIXTURE_API_KEY": "fixture-secret-value"})
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def test_actual_http_model_binding_auth_and_probe(self):
        result = run_profile(self.p, REQUEST)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["text"], "answer")
        self.assertEqual(self.last_request["model"], "fixture-model")
        self.assertEqual(self.last_request["reasoning_effort"], "low")
        self.assertEqual(self.last_request["max_tokens"], 30)
        self.assertEqual(self.last_auth, "Bearer fixture-secret-value")
        self.assertNotIn("fixture-secret-value", json.dumps(result))
        self.assertTrue(probe_profile(self.p)["available"])

    def test_explicit_usage_pricing_never_hardcodes_vendor_prices(self):
        del self.p["cost_per_call"]
        self.p.update(price_per_million_input_tokens=1, price_per_million_output_tokens=2)
        result = run_profile(self.p, REQUEST)
        self.assertAlmostEqual(result["cost"], .00002)

    def test_missing_credentials_fail_before_request(self):
        self.p["transport"]["api_key_env"] = "XDG_INTENTIONALLY_UNAVAILABLE_KEY"
        with self.assertRaisesRegex(ValueError, "credential"):
            run_profile(self.p, REQUEST)

    def test_response_truncation_tool_calls_empty_and_invalid_json(self):
        for finish, content in [("length", "partial"), ("tool_calls", None), ("stop", "")]:
            with self.subTest(finish=finish, content=content):
                type(self).response = {"choices": [{"finish_reason": finish, "message": {"content": content}}]}
                self.assertEqual(run_profile(self.p, REQUEST)["reason"], "incomplete_response")
        type(self).response = b"not-json"
        self.assertEqual(run_profile(self.p, REQUEST)["reason"], "invalid_response")

    def test_rate_limit_and_redirect_do_not_leak_error_body_or_follow_redirect(self):
        for status in (429, 302):
            with self.subTest(status=status):
                type(self).status = status
                type(self).response = b"fixture-secret-value"
                result = run_profile(self.p, REQUEST)
                self.assertEqual(result["http_status"], status)
                self.assertEqual(result["retryable"], status == 429)
                self.assertNotIn("fixture-secret-value", json.dumps(result))

    def test_response_limit_and_secret_redaction(self):
        type(self).response["choices"][0]["message"]["content"] = "fixture-secret-value"
        self.assertEqual(run_profile(self.p, REQUEST)["text"], "[redacted]")
        self.p["max_output_bytes"] = 10
        self.assertEqual(run_profile(self.p, REQUEST)["reason"], "output_limit")

    def test_model_override_plaintext_remote_and_url_credentials_rejected(self):
        self.p["transport"]["parameters"] = {"model": "another"}
        with self.assertRaisesRegex(ValueError, "reserved"):
            run_profile(self.p, REQUEST)
        del self.p["transport"]["parameters"]
        for base in ("http://example.com", "https://name:secret@example.com", "https://example.com?key=secret"):
            with self.subTest(base=base), self.assertRaises(ValueError):
                self.p["transport"]["base_url"] = base
                run_profile(self.p, REQUEST)

    def test_trickling_http_response_obeys_total_deadline_and_is_not_retried(self):
        type(self).trickle = True
        self.p["timeout_s"] = .2
        started = time.monotonic()
        result = run_profile(self.p, REQUEST)
        self.assertEqual(result["reason"], "transport_timeout")
        self.assertTrue(result["outcome_unknown"])
        self.assertFalse(result["retryable"])
        self.assertLess(time.monotonic() - started, 2)

    def test_response_model_must_match_the_pinned_profile(self):
        type(self).response["model"] = "different-unevaluated-model"
        self.assertEqual(run_profile(self.p, REQUEST)["reason"], "provider_model_mismatch")
        self.p["transport"]["accepted_response_model_ids"] = ["different-unevaluated-model"]
        self.assertEqual(run_profile(self.p, REQUEST)["status"], "ok")
        del type(self).response["model"]
        self.assertEqual(run_profile(self.p, REQUEST)["reason"], "provider_model_mismatch")

    def test_profile_token_limit_is_sent_without_request_override(self):
        self.p["max_output_tokens"] = 7
        request = {"messages": REQUEST["messages"]}
        self.assertEqual(run_profile(self.p, request)["status"], "ok")
        self.assertEqual(self.last_request["max_tokens"], 7)
        self.p["transport"]["parameters"] = {"max_tokens": 1000}
        with self.assertRaisesRegex(ValueError, "token limit"):
            run_profile(self.p, request)


if __name__ == "__main__":
    unittest.main()
