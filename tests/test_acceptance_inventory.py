"""A capability list must trace to executable evidence, without approving itself."""
from copy import deepcopy
from pathlib import Path
import unittest

from devgov.core import Registry, read_json
from scripts.benchmark_product import measured, validate_inventory


ROOT = Path(__file__).resolve().parents[1]


class AcceptanceInventoryTests(unittest.TestCase):
    def setUp(self):
        self.registry = Registry(ROOT)
        self.inventory = read_json(ROOT / "governance/development-target.json")

    def validate(self):
        return validate_inventory(ROOT, self.inventory, self.registry)

    def test_every_declared_capability_maps_to_real_scheduled_evidence(self):
        result = self.validate()
        self.assertEqual(result["status"], "pass", result["errors"])
        self.assertEqual(len(result["capabilities"]), len(self.inventory["requirements"]))
        self.assertTrue(all(row["runnable_check_ids"] for row in result["capabilities"]))
        self.assertFalse(result["verification_executed"])
        self.assertFalse(result["program_completion_authorized"])

    def test_missing_function_cannot_be_hidden_by_deleting_its_mapping(self):
        obligation = self.inventory["requirements"][0]["obligation"]
        self.inventory["requirements"] = [r for r in self.inventory["requirements"] if r["obligation"] != obligation]
        result = self.validate()
        self.assertEqual(result["status"], "failed")
        self.assertTrue(any("no capability mapping" in error for error in result["errors"]))

    def test_nonexistent_and_external_paths_do_not_count_as_verification(self):
        for path in ["tests/test_nonexistent.py", "../outside.py", "/tmp/outside.py"]:
            with self.subTest(path=path):
                self.inventory["requirements"][0]["verification"] = [path]
                result = self.validate()
                self.assertEqual(result["status"], "failed")

    def test_documentation_alone_is_not_a_runnable_acceptance(self):
        self.inventory["requirements"][0]["verification"] = ["README.md"]
        result = self.validate()
        self.assertEqual(result["status"], "failed")
        self.assertTrue(any("no runnable verification" in error for error in result["errors"]))

    def test_duplicate_and_unknown_capabilities_fail(self):
        self.inventory["requirements"].append(deepcopy(self.inventory["requirements"][0]))
        self.inventory["requirements"][-1]["obligation"] = "OBL-not-registered"
        result = self.validate()
        self.assertEqual(result["status"], "failed")
        self.assertTrue(any("duplicate" in error for error in result["errors"]))
        self.assertTrue(any("unknown obligation" in error for error in result["errors"]))

    def test_done_metadata_never_grants_completion(self):
        for capability in self.inventory["requirements"]:
            capability["state"] = "accepted"
        result = self.validate()
        self.assertFalse(result["program_completion_authorized"])
        self.assertFalse(result["evidence_authenticated"])

    def test_measured_gate_cannot_pass_a_zero_latency_budget(self):
        result = measured(lambda: sum(range(100)), repetitions=5, warmups=0, budget_ms=0)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(len(result["samples_ms"]), 5)
        self.assertEqual(result["p95_ms"], max(result["samples_ms"]))
