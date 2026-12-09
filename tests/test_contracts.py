from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from devgov.contracts import (generated_bindings, pointer, quantity_schema,
                              validate_contract, validate_instance, write_bindings)


def contract():
    return {"schema_version": 1, "id": "TaskBudget", "schema": {
        "type": "object", "additionalProperties": False,
        "required": ["check", "cleanup", "budget", "attempts"],
        "properties": {"check": quantity_schema(["s", "ms"], minimum=0, maximum=120),
                       "cleanup": quantity_schema(["s", "ms"], minimum=0),
                       "budget": quantity_schema(["s", "ms"], minimum=0),
                       "attempts": {"type": "integer", "minimum": 1, "maximum": 3}}},
        "authorities": [{"path": "/properties/check", "owner": "governance_owner"}],
        "constraints": [{"id": "within-budget", "op": "le",
                         "left": {"op": "sum", "args": [{"op": "product", "args": [
                             {"ref": "/check"}, {"ref": "/attempts"}]}, {"ref": "/cleanup"}]},
                         "right": {"ref": "/budget"}}]}


def instance():
    return {"check": {"value": 500, "unit": "ms"}, "cleanup": {"value": 1, "unit": "s"},
            "budget": {"value": 2, "unit": "s"}, "attempts": 2}


class ContractTests(unittest.TestCase):
    def test_units_and_derived_budget_are_validated(self):
        c, value = contract(), instance()
        self.assertEqual(validate_instance(c, value)["status"], "pass")
        value["attempts"] = 3
        result = validate_instance(c, value)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["errors"][0]["constraint_id"], "within-budget")

    def test_invalid_type_boolean_units_and_canonical_bounds_fail(self):
        for replacement in [{"value": True, "unit": "ms"}, {"value": 1, "unit": "USD"},
                            {"value": 121000, "unit": "ms"}, {"value": -1, "unit": "ms"},
                            {"value": "10", "unit": "ms"}, {"value": 1, "unit": "ms", "extra": True}]:
            value = instance()
            value["check"] = replacement
            with self.subTest(replacement=replacement):
                self.assertEqual(validate_instance(contract(), value)["status"], "failed")

    def test_dimension_mismatch_and_division_by_zero_do_not_pass(self):
        c = contract()
        c["constraints"][0]["right"] = {"value": 4, "unit": "MiB"}
        self.assertIn("dimension", validate_instance(c, instance())["errors"][0]["message"])
        c["constraints"][0]["right"] = {"op": "ratio", "args": [{"ref": "/budget"}, 0]}
        self.assertIn("zero", validate_instance(c, instance())["errors"][0]["message"])

    def test_ratio_derives_dimensionless_value(self):
        c = contract()
        c["constraints"] = [{"id": "ratio", "op": "eq", "left": {"op": "ratio", "args": [
            {"ref": "/budget"}, {"ref": "/cleanup"}]}, "right": 2}]
        self.assertEqual(validate_instance(c, instance())["status"], "pass")

    def test_conflicting_authority_is_rejected(self):
        c = contract()
        c["authorities"].append({"path": "/properties", "owner": "worker"})
        with self.assertRaisesRegex(ValueError, "conflicting"):
            validate_contract(c)
        c["authorities"][-1]["owner"] = "governance_owner"
        self.assertTrue(validate_contract(c))

    def test_unknown_arithmetic_cannot_execute_code(self):
        c = contract()
        c["constraints"][0]["left"] = {"op": "__import__('os').system", "args": ["touch bad"]}
        with self.assertRaisesRegex(ValueError, "operator"):
            validate_contract(c)

    def test_derived_expression_complexity_is_bounded(self):
        c = contract()
        expression = 1
        for _ in range(14):
            expression = {"op": "sum", "args": [expression]}
        c["constraints"][0]["left"] = expression
        with self.assertRaisesRegex(ValueError, "complexity"):
            validate_contract(c)

    def test_remote_references_are_not_fetched(self):
        c = contract()
        c["schema"]["properties"]["check"] = {"$ref": "https://example.invalid/not-loaded.json"}
        with self.assertRaisesRegex(ValueError, "document-local"):
            validate_contract(c)

    def test_remote_ref_in_less_common_schema_keyword_is_rejected(self):
        c = {"schema_version": 1, "id": "NoRemote", "schema": {
            "type": "array", "unevaluatedItems": {"$ref": "https://example.invalid/hidden.json"}}}
        with self.assertRaisesRegex(ValueError, "document-local"):
            validate_instance(c, [1])

    def test_reference_resolver_itself_cannot_retrieve_network_resources(self):
        from devgov.contracts import LOCAL_REFERENCES_ONLY, QuantityValidator
        from referencing.exceptions import Unresolvable
        with self.assertRaises(Unresolvable):
            QuantityValidator({"$ref": "https://example.invalid/unloaded"},
                              registry=LOCAL_REFERENCES_ONLY).validate(1)

    def test_malformed_schema_is_a_normal_validation_error(self):
        c = contract()
        c["schema"]["type"] = "not-a-type"
        with self.assertRaisesRegex(ValueError, "invalid JSON Schema"):
            validate_contract(c)

    def test_nonprogressing_recursive_reference_is_a_normal_validation_error(self):
        c = {"schema_version": 1, "id": "recursive", "schema": {
            "$ref": "#/$defs/loop", "$defs": {"loop": {"$ref": "#/$defs/loop"}}}}
        with self.assertRaisesRegex(ValueError, "recursive contract"):
            validate_instance(c, {})

    def test_local_schema_reference_and_generated_types(self):
        c = contract()
        c["schema"]["$defs"] = {"Duration": c["schema"]["properties"]["check"]}
        c["schema"]["properties"]["check"] = {"$ref": "#/$defs/Duration"}
        self.assertEqual(validate_instance(c, instance())["status"], "pass")
        result = generated_bindings(c)
        self.assertIn("export type TaskBudget", result["bindings.d.ts"])
        self.assertIn('"s" | "ms"', result["bindings.d.ts"])
        self.assertEqual(json.loads(result["schema.json"])["x-xdg-contract-sha256"], validate_contract(c))

    def test_binding_drift_is_detected_without_overwriting(self):
        with tempfile.TemporaryDirectory() as directory:
            c = contract()
            write_bindings(c, directory)
            self.assertEqual(write_bindings(c, directory, check=True)["status"], "pass")
            c["schema"]["properties"]["attempts"]["maximum"] = 4
            before = (Path(directory) / "bindings.d.ts").read_bytes()
            result = write_bindings(c, directory, check=True)
            self.assertEqual(result["status"], "failed")
            self.assertEqual(set(result["mismatches"]), {"schema.json", "bindings.d.ts"})
            self.assertEqual((Path(directory) / "bindings.d.ts").read_bytes(), before)

    def test_schema_hash_is_canonical_and_input_unchanged(self):
        c, value = contract(), instance()
        before = deepcopy(c)
        a = validate_instance(c, value)
        b = validate_instance(json.loads(json.dumps(c, sort_keys=True)), value)
        self.assertEqual(a, b)
        self.assertEqual(c, before)

    def test_json_pointers_escape_and_missing_references(self):
        self.assertEqual(pointer({"a/b": {"~name": [2]}}, "/a~1b/~0name/0"), 2)
        for bad in ["not-a-pointer", "/a~2b", "/missing"]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                pointer({}, bad)


if __name__ == "__main__":
    unittest.main()
