import copy
from pathlib import Path
import unittest

import tiktoken

from devgov.context import benchmark_context, build_packet, retrieve_chunk
from devgov.core import Registry, canonical


ROOT = Path(__file__).resolve().parents[1]


class ContextPacketTests(unittest.TestCase):
    def setUp(self):
        self.registry = Registry(ROOT)
        self.task = {
            "schema_version": 1, "id": "CTX-1", "goal": "継続判定を実装して検証する",
            "revision": "candidate-2", "base_revision": "base-1", "snapshot": self.registry.snapshot,
            "target_id": "product", "actor": "worker-a", "role": "worker", "risk_profile": "standard",
            "paths": ["devgov/core.py"], "requirement_ids": ["CON-001"],
            "check_ids": list(self.registry.project["checks"]), "authorization_ref": "delegation-fixture",
        }

    def packet(self, **options):
        return build_packet(self.registry, self.task, options.pop("max_tokens", 16000), **options)

    def test_token_count_matches_actual_tokenizer_and_exact_boundary(self):
        result = self.packet()
        exact = len(tiktoken.get_encoding("cl100k_base").encode(canonical(result["payload"]).decode(), disallowed_special=()))
        self.assertEqual(result["token_count"], exact)
        self.assertEqual(self.packet(max_tokens=exact)["manifest"], result["manifest"])
        with self.assertRaisesRegex(ValueError, "overflow"):
            self.packet(max_tokens=exact - 1)

    def test_context_delta_and_content_addressed_retrieval(self):
        first = self.packet()
        second = self.packet(previous=first["manifest"])
        self.assertEqual(second["delta"]["changed"], [])
        self.task["revision"] = "candidate-3"
        changed = self.packet(previous=first["manifest"])
        self.assertTrue(changed["delta"]["revision_changed"])
        self.assertNotEqual(first["manifest"]["payload_sha256"], changed["manifest"]["payload_sha256"])
        for key, value in first["manifest"]["chunks"].items():
            self.assertEqual(retrieve_chunk(self.registry, key, value)["sha256"], value)
        with self.assertRaisesRegex(ValueError, "stale"):
            retrieve_chunk(self.registry, "record:CON-001", "wrong")

    def test_missing_authority_binding_or_mandatory_check_is_rejected(self):
        for field in ("snapshot", "authorization_ref", "base_revision", "check_ids"):
            with self.subTest(field=field):
                task = copy.deepcopy(self.task)
                del task[field]
                with self.assertRaises((ValueError, KeyError)):
                    build_packet(self.registry, task, 16000)
        self.task["check_ids"] = ["CHK-001"]
        with self.assertRaisesRegex(ValueError, "omitted"):
            self.packet()

    def test_recall_benchmark_is_measured_and_can_fail(self):
        cases = [{"id": "runtime", "paths": ["devgov/core.py"],
                  "expected_ids": ["POL-001", "CON-001", "CON-004"]}]
        result = benchmark_context(self.registry, cases)
        self.assertEqual(result["status"], "pass")
        self.assertEqual(result["cases"][0]["recall"], 1)
        self.assertGreater(result["cases"][0]["full_registry_tokens"], result["cases"][0]["selected_tokens"])
        cases[0]["expected_ids"].append("CON-unregistered")
        self.assertEqual(benchmark_context(self.registry, cases)["status"], "failed")

    def test_stale_policy_and_history_cannot_enter_new_packet(self):
        self.task["snapshot"] = "old"
        with self.assertRaisesRegex(ValueError, "stale"):
            self.packet()
        with self.assertRaisesRegex(ValueError, "active"):
            retrieve_chunk(self.registry, "record:ADR-001")
