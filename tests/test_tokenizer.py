"""Real encoder regressions: cold cache, blocked networking and exact tokens."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
ASSET = ROOT / "devgov/tokenizer_data/cl100k_base.tiktoken"
URL = "https://openaipublic.blob.core.windows.net/encodings/cl100k_base.tiktoken"
SHA256 = "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7"
# Recorded with the upstream tiktoken 0.14.0 encoder, without special-token
# interpretation; the first four examples also occur in OpenAI's token-counting
# cookbook. Assert token IDs, not just counts, so a substituted encoding fails.
VECTORS = {
    "hello world": [15339, 1917],
    "antidisestablishmentarianism": [519, 85342, 34500, 479, 8997, 2191],
    "2 + 2 = 4": [17, 489, 220, 17, 284, 220, 19],
    "お誕生日おめでとう": [33334, 45918, 243, 21990, 9080, 33334, 62004, 16556, 78699],
    "def add(a, b):\n    return a + b\n": [755, 923, 2948, 11, 293, 997, 262, 471, 264, 489, 293, 198],
    "<|endoftext|>": [27, 91, 8862, 728, 428, 91, 29],
    "👩🏽‍💻\r\n  café\t漢字": [9468, 239, 102, 9468, 237, 121, 378, 235, 93273, 119, 319, 220, 53050, 197, 78256, 95, 19113],
    "": [],
}
OFFLINE = '''
import json, sys
network_attempts = []
def no_network(event, args):
    if event in ('socket.getaddrinfo', 'socket.connect', 'socket.connect_ex'):
        network_attempts.append(event)
        raise PermissionError('test forbids outbound networking')
sys.addaudithook(no_network)
'''


class ExactOfflineTokenizerTests(unittest.TestCase):
    def run_offline(self, code, cache, pythonpath=ROOT):
        environment = {**os.environ, "TIKTOKEN_CACHE_DIR": str(cache),
                       "DATA_GYM_CACHE_DIR": str(cache), "PYTHONPATH": str(pythonpath)}
        result = subprocess.run([sys.executable, "-c", OFFLINE + code], cwd=pythonpath,
                                env=environment, text=True, capture_output=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def test_real_default_encoder_works_with_empty_disabled_and_unusable_caches(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            empty = base / "empty"
            empty.mkdir()
            not_directory = base / "not-a-directory"
            not_directory.write_text("cache is intentionally unusable")
            for cache in (empty, "", not_directory):
                with self.subTest(cache=str(cache)):
                    result = self.run_offline(f'''
from devgov.context import token_counter
from devgov.tokenizer import exact_encoding
vectors = {VECTORS!r}
encoder, identity = exact_encoding('cl100k_base')
count, info = token_counter('tiktoken:cl100k_base')
for text, expected in vectors.items():
    actual = encoder.encode(text, disallowed_special=())
    assert actual == expected, (text, actual, expected)
    assert count(text) == len(expected)
assert encoder.encode('<|endoftext|>', allowed_special='all') == [100257]
assert info['data_source'] == 'bundled'
assert info['vocabulary_sha256'] == {SHA256!r}
assert len(info['definition_sha256']) == 64
assert network_attempts == []
print(json.dumps(info))
''', cache)
                    self.assertTrue(result["exact"])
            self.assertEqual(list(empty.iterdir()), [])
            self.assertEqual(not_directory.read_text(), "cache is intentionally unusable")

    def test_upstream_encoder_is_identical_on_multilingual_code_and_special_tokens(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory)
            (cache / hashlib.sha1(URL.encode()).hexdigest()).write_bytes(ASSET.read_bytes())
            result = self.run_offline(f'''
import tiktoken
from devgov.tokenizer import exact_encoding
upstream = tiktoken.get_encoding('cl100k_base')
bundled, _ = exact_encoding('cl100k_base')
texts = list({VECTORS!r})
texts += [chr(value) + ' XDG\\n123  ' + chr(value + 1) for value in range(32, 65000, 257)]
for text in texts:
    assert bundled.encode(text, disallowed_special=()) == upstream.encode(text, disallowed_special=())
for token in ['<|endoftext|>', '<|fim_prefix|>', '<|fim_middle|>', '<|fim_suffix|>', '<|endofprompt|>']:
    assert bundled.encode(token, allowed_special='all') == upstream.encode(token, allowed_special='all')
assert network_attempts == []
print(json.dumps({{'compared_inputs': len(texts), 'network_attempts': network_attempts}}))
''', cache)
            self.assertGreater(result["compared_inputs"], 250)

    def test_unprovisioned_optional_encodings_are_actionable_without_network(self):
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_offline('''
from devgov.context import token_counter
messages = []
for name in ['gpt2', 'r50k_base', 'p50k_base', 'p50k_edit', 'o200k_base', 'o200k_harmony']:
    try:
        token_counter('tiktoken:' + name)
    except ValueError as error:
        message = str(error)
        assert 'TIKTOKEN_CACHE_DIR' in message
        assert 'does not download' in message
        assert 'ProxyError' not in message and 'http' not in message
        messages.append(message)
    else:
        raise AssertionError('unprovisioned encoding must fail closed')
assert network_attempts == []
print(json.dumps({'rejected': len(messages), 'network_attempts': network_attempts}))
''', directory)
            self.assertEqual(result["rejected"], 6)
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_corrupt_optional_cache_is_rejected_without_refetch_or_rewrite(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory)
            url = "https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken"
            bad = cache / hashlib.sha1(url.encode()).hexdigest()
            bad.write_bytes(b"corrupt vocabulary")
            self.run_offline('''
from devgov.context import token_counter
try:
    token_counter('tiktoken:o200k_base')
except ValueError as error:
    assert 'corrupt' in str(error)
else:
    raise AssertionError('corrupt cache must be rejected')
assert network_attempts == []
print(json.dumps({'network_attempts': network_attempts}))
''', cache)
            self.assertEqual(bad.read_bytes(), b"corrupt vocabulary")
            self.assertEqual(list(cache.iterdir()), [bad])

    def test_missing_or_corrupt_bundled_data_fails_closed_without_fallback(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            package = base / "devgov"
            package.mkdir()
            (package / "__init__.py").write_text("")
            shutil.copyfile(ROOT / "devgov/tokenizer.py", package / "tokenizer.py")
            (package / "tokenizer_data").mkdir()
            asset = package / "tokenizer_data/cl100k_base.tiktoken"
            for contents, message in ((None, "missing or unreadable"), (b"bad vocabulary", "integrity check failed")):
                if contents is not None:
                    asset.write_bytes(contents)
                with self.subTest(contents=contents):
                    self.run_offline(f'''
from devgov.tokenizer import exact_encoding
try:
    exact_encoding('cl100k_base')
except ValueError as error:
    assert {message!r} in str(error)
    assert 'reinstall XDG' in str(error)
else:
    raise AssertionError('bundled data failure must be explicit')
assert network_attempts == []
print(json.dumps({{'network_attempts': network_attempts}}))
''', base / "empty-cache", base)

    def test_unknown_encoding_and_provenance(self):
        from devgov.context import token_counter
        with self.assertRaisesRegex(ValueError, "unsupported tiktoken encoding"):
            token_counter("tiktoken:unknown-encoding")
        provenance = json.loads((ASSET.parent / "PROVENANCE.json").read_text())
        self.assertEqual(hashlib.sha256(ASSET.read_bytes()).hexdigest(), SHA256)
        self.assertEqual(provenance["assets"][0]["sha256"], SHA256)
        self.assertEqual(provenance["license"], "MIT")
        self.assertIn("Copyright (c) 2022 OpenAI, Shantanu Jain", (ASSET.parent / provenance["license_file"]).read_text())


if __name__ == "__main__":
    unittest.main()
