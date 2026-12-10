"""Real local tokenizer definitions must never hide full-payload overflow."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from tokenizers import Tokenizer, models, normalizers, pre_tokenizers, processors

from devgov.context import build_packet, token_counter
from devgov.core import Registry, canonical


ROOT = Path(__file__).resolve().parents[1]
SAMPLE = "hello world hello world hello world"


def basic():
    tokenizer = Tokenizer(models.WordLevel(
        {"[UNK]": 0, "hello": 1, "world": 2, "[PAD]": 3, "[BOS]": 4, "[EOS]": 5},
        unk_token="[UNK]"))
    tokenizer.pre_tokenizer = pre_tokenizers.Whitespace()
    return tokenizer


class LocalTokenizerCountingTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name) / "tokenizer.json"

    def save_counter(self, tokenizer):
        tokenizer.save(str(self.path))
        return token_counter("tokenizers-file:" + str(self.path))

    def test_saved_left_and_right_truncation_cannot_reduce_counted_input(self):
        expected = len(basic().encode(SAMPLE).ids)
        self.assertEqual(expected, 6)
        for direction in ("left", "right"):
            with self.subTest(direction=direction):
                tokenizer = basic()
                tokenizer.enable_truncation(max_length=2, direction=direction, stride=1)
                self.assertEqual(len(tokenizer.encode(SAMPLE).ids), 2)
                count, info = self.save_counter(tokenizer)
                self.assertEqual(count(SAMPLE), expected)
                self.assertTrue(info["exact"])
                self.assertFalse(info["counting_options"]["truncation"])
                # The adapter changes only its own loaded instance.
                self.assertEqual(len(tokenizer.encode(SAMPLE).ids), 2)
                self.assertEqual(len(Tokenizer.from_file(str(self.path)).encode(SAMPLE).ids), 2)

    def test_padding_is_removed_without_erasing_configured_special_tokens(self):
        for direction in ("left", "right"):
            with self.subTest(direction=direction):
                tokenizer = basic()
                tokenizer.enable_padding(length=16, direction=direction, pad_id=3, pad_token="[PAD]")
                tokenizer.enable_truncation(max_length=4)
                tokenizer.post_processor = processors.TemplateProcessing(
                    single="[BOS] $A [EOS]", special_tokens=[("[BOS]", 4), ("[EOS]", 5)])
                self.assertEqual(len(tokenizer.encode(SAMPLE).ids), 16)
                count, info = self.save_counter(tokenizer)
                self.assertEqual(count(SAMPLE), 8)
                self.assertEqual(count(""), 2)
                self.assertEqual(info["counting_options"],
                                 {"truncation": False, "padding": False, "add_special_tokens": True})
        tokenizer = basic()
        tokenizer.enable_padding(pad_to_multiple_of=16, pad_id=3, pad_token="[PAD]")
        self.assertEqual(len(tokenizer.encode(SAMPLE).ids), 16)
        count, _ = self.save_counter(tokenizer)
        self.assertEqual(count(SAMPLE), 6)
        self.assertEqual(count(""), 0)

    def test_normalizer_and_postprocessor_still_define_the_count(self):
        tokenizer = basic()
        tokenizer.normalizer = normalizers.Replace("hello", "hello world")
        tokenizer.post_processor = processors.TemplateProcessing(
            single="[BOS] $A [EOS]", special_tokens=[("[BOS]", 4), ("[EOS]", 5)])
        expected = tokenizer.encode("hello").ids
        self.assertEqual(expected, [4, 1, 2, 5])
        tokenizer.enable_padding(length=16, pad_id=3, pad_token="[PAD]")
        tokenizer.enable_truncation(max_length=2)
        count, _ = self.save_counter(tokenizer)
        self.assertEqual(count("hello"), len(expected))

    def test_stochastic_bpe_dropout_is_rejected_without_changing_the_model(self):
        for dropout in (None, 0.0, 0.5, 1.0):
            with self.subTest(dropout=dropout):
                tokenizer = Tokenizer(models.BPE(
                    vocab={"[UNK]": 0, "a": 1, "b": 2, "ab": 3, "aba": 4},
                    merges=[("a", "b"), ("ab", "a")], dropout=dropout, unk_token="[UNK]"))
                tokenizer.pre_tokenizer = pre_tokenizers.Whitespace()
                tokenizer.save(str(self.path))
                original = self.path.read_bytes()
                identifier = "tokenizers-file:" + str(self.path)
                if dropout in (None, 0):
                    count, info = token_counter(identifier)
                    self.assertEqual([count("aba aba aba aba") for _ in range(5)], [4] * 5)
                    self.assertTrue(info["exact"])
                else:
                    with self.assertRaisesRegex(ValueError, "BPE dropout must be disabled for deterministic counting"):
                        token_counter(identifier)
                self.assertEqual(self.path.read_bytes(), original)
                self.assertEqual(Tokenizer.from_file(str(self.path)).model.dropout, dropout)

    def test_packet_rejects_hidden_overflow_and_accepts_only_the_full_exact_boundary(self):
        tokenizer = basic()
        tokenizer.enable_truncation(max_length=2)
        self.save_counter(tokenizer)
        identifier = "tokenizers-file:" + str(self.path)
        registry = Registry(ROOT)
        task = {"schema_version": 1, "id": "local-tokenizer-full-input", "goal": "入力全体を検証する",
                "revision": "candidate", "base_revision": "base", "snapshot": registry.snapshot,
                "target_id": "product", "actor": "worker", "role": "worker", "risk_profile": "standard",
                "paths": ["devgov/context.py"], "requirement_ids": ["CON-001"],
                "check_ids": list(registry.project["checks"]), "authorization_ref": "local-fixture-delegation"}
        packet = build_packet(registry, task, 100000, tokenizer=identifier)
        text = canonical(packet["payload"]).decode("utf-8")
        expected = len(basic().encode(text).ids)
        self.assertGreater(expected, 100)
        self.assertEqual(len(tokenizer.encode(text).ids), 2)
        self.assertEqual(packet["token_count"], expected)
        for budget in (2, expected - 1):
            with self.subTest(budget=budget), self.assertRaisesRegex(ValueError, "context token overflow"):
                build_packet(registry, task, budget, tokenizer=identifier)
        exact = build_packet(registry, task, expected, tokenizer=identifier)
        self.assertEqual(exact["payload"], packet["payload"])
        self.assertFalse(exact["permission_granted"])

    def test_original_file_hash_and_effective_counting_configuration_are_bound(self):
        tokenizer = basic()
        tokenizer.enable_truncation(max_length=2)
        tokenizer.enable_padding(length=16, pad_id=3, pad_token="[PAD]")
        tokenizer.save(str(self.path))
        original = self.path.read_bytes()
        count, info = token_counter("tokenizers-file:" + str(self.path))
        self.assertEqual(count(SAMPLE), 6)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(info["definition_sha256"], hashlib.sha256(original).hexdigest())
        effective = {"definition_sha256": info["definition_sha256"], "counting_options": info["counting_options"]}
        self.assertEqual(info["counting_configuration_sha256"], hashlib.sha256(canonical(effective)).hexdigest())
        _, repeated = token_counter("tokenizers-file:" + str(self.path))
        self.assertEqual(repeated, info)

    def test_real_local_tokenizer_counting_requires_no_network(self):
        tokenizer = basic()
        tokenizer.enable_truncation(max_length=2)
        tokenizer.enable_padding(length=16, pad_id=3, pad_token="[PAD]")
        tokenizer.save(str(self.path))
        code = '''
import json, sys
attempts = []
def offline(event, args):
    if event in {'socket.connect', 'socket.connect_ex', 'socket.getaddrinfo'}:
        attempts.append(event)
        raise PermissionError('offline local tokenizer regression')
sys.addaudithook(offline)
from devgov.context import token_counter
count, info = token_counter('tokenizers-file:' + sys.argv[1])
assert count('hello world hello world hello world') == 6
assert attempts == []
print(json.dumps({'count': count('hello world'), 'network_attempts': attempts}))
'''
        result = subprocess.run([sys.executable, "-c", code, str(self.path)], cwd=ROOT,
                                env={**os.environ, "PYTHONPATH": str(ROOT)}, capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(json.loads(result.stdout), {"count": 2, "network_attempts": []})


if __name__ == "__main__":
    unittest.main()
