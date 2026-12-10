import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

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
        # The independent upstream encoder reads the real verified vocabulary;
        # this oracle must not depend on a developer's warm cache or download.
        with tempfile.TemporaryDirectory() as cache:
            key = hashlib.sha1(b"https://openaipublic.blob.core.windows.net/encodings/cl100k_base.tiktoken").hexdigest()
            shutil.copyfile(ROOT / "devgov/tokenizer_data/cl100k_base.tiktoken", Path(cache) / key)
            with patch.dict(os.environ, {"TIKTOKEN_CACHE_DIR": cache}):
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

    def test_packet_contains_typed_contract_and_executable_check_not_just_references(self):
        packet = self.packet()
        context = packet["payload"]["context"]
        contract = context["resolved_contracts"]["execution-budget"]
        constraint = next(row for row in contract["constraints"] if row["id"] == "stage-covers-checks")
        self.assertEqual(constraint["left"], {"ref": "/check_total"})
        self.assertEqual(constraint["right"], {"ref": "/stage_budget"})
        self.assertEqual(constraint["op"], "le")
        self.assertEqual(context["check_definitions"]["CHK-005"]["argv"],
                         ["{python}", "scripts/check_contracts.py"])
        self.assertEqual(set(context["checks"]), set(context["check_definitions"]))
        for key in ("contract:execution-budget", "check:CHK-005"):
            fetched = retrieve_chunk(self.registry, key, packet["manifest"]["chunks"][key])
            self.assertTrue(fetched["value"])
        self.assertEqual(self.registry.record("CON-006")["resolved_contracts"],
                         {"execution-budget": contract})

    def test_contract_and_check_changes_invalidate_individual_chunks(self):
        first = self.packet()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copytree(ROOT / "governance", root / "governance")
            contract_path = root / "governance/contracts/execution-budget.json"
            contract = json.loads(contract_path.read_text())
            contract["schema"]["properties"]["max_candidates"]["maximum"] = 999
            contract_path.write_text(json.dumps(contract))
            project_path = root / "governance/project.json"
            project = json.loads(project_path.read_text())
            project["checks"]["CHK-005"]["argv"].append("--changed-contract-check")
            project_path.write_text(json.dumps(project))
            changed_registry = Registry(root)
            task = {**self.task, "snapshot": changed_registry.snapshot}
            changed = build_packet(changed_registry, task, 16000, previous=first["manifest"])
            self.assertTrue(changed["delta"]["policy_changed"])
            self.assertEqual(changed["delta"]["changed"], ["check:CHK-005", "contract:execution-budget"])
            for key in changed["delta"]["changed"]:
                with self.assertRaisesRegex(ValueError, "stale"):
                    retrieve_chunk(changed_registry, key, first["manifest"]["chunks"][key])

    def test_unused_contracts_do_not_enter_scoped_packet(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copytree(ROOT / "governance", root / "governance")
            unused = copy.deepcopy(self.registry.contracts["execution-budget"])
            unused["id"] = "unrelated-contract"
            (root / "governance/contracts/unrelated-contract.json").write_text(json.dumps(unused))
            registry = Registry(root)
            result = build_packet(registry, {**self.task, "snapshot": registry.snapshot}, 16000)
            self.assertNotIn("unrelated-contract", result["payload"]["context"]["resolved_contracts"])
            self.assertNotIn("contract:unrelated-contract", result["manifest"]["chunks"])

    def test_explicit_additional_check_is_included_budgeted_and_hashed(self):
        self.registry.project["checks"]["CHK-EXTRA"] = {
            "layer": "static", "argv": ["{python}", "-c", "print('extra')"],
            "timeout_s": 1, "covers": ["POL-006"]}
        affected = self.registry.context(self.task["paths"], self.task["requirement_ids"])
        self.assertNotIn("CHK-EXTRA", affected["checks"])
        self.task["check_ids"].append("CHK-EXTRA")
        packet = self.packet()
        self.assertEqual(packet["payload"]["context"]["check_definitions"]["CHK-EXTRA"],
                         self.registry.project["checks"]["CHK-EXTRA"])
        self.assertIn("check:CHK-EXTRA", packet["manifest"]["chunks"])
        with self.assertRaisesRegex(ValueError, "overflow"):
            self.packet(max_tokens=packet["token_count"] - 1)
        self.registry.project["checks"]["CHK-EXTRA"]["argv"][-1] = "print('changed')"
        changed = self.packet(previous=packet["manifest"])
        self.assertEqual(changed["delta"]["changed"], ["check:CHK-EXTRA"])

    def test_missing_or_external_contract_reference_fails_instead_of_omitting_content(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copytree(ROOT / "governance", root / "governance")
            record_path = root / "governance/records/CON-006.json"
            record = json.loads(record_path.read_text())
            for reference in ("governance/contracts/missing.json", "../execution-budget.json",
                              "/tmp/execution-budget.json", "governance/contracts/../execution-budget.json",
                              "governance/contracts//execution-budget.json", None):
                with self.subTest(reference=reference):
                    record["data"]["contract_file"] = reference
                    record_path.write_text(json.dumps(record))
                    with self.assertRaisesRegex(ValueError, "contract_file"):
                        Registry(root)

    def test_symlinked_contract_is_not_loaded_into_normative_context(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "project"
            shutil.copytree(ROOT / "governance", root / "governance")
            contract_path = root / "governance/contracts/execution-budget.json"
            outside = Path(directory) / "external-contract.json"
            contract_path.rename(outside)
            contract_path.symlink_to(outside)
            with self.assertRaisesRegex(ValueError, "repository file"):
                Registry(root)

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
