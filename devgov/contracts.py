"""JSON Schema contracts with explicit units, bounded arithmetic and bindings.

Draft 2020-12 validation is delegated to jsonschema. XDG adds quantity and
cross-field relation checks; expressions are data, never Python/JavaScript code.
"""
from copy import deepcopy
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re

from jsonschema import Draft202012Validator, ValidationError, validators
from jsonschema.exceptions import SchemaError
from referencing import Registry as ReferenceRegistry
from referencing.exceptions import NoSuchResource, Unresolvable

from .core import canonical, require
from .continuity import nonblank


UNITS = {
    "1": ({}, Decimal(1)), "count": ({"count": 1}, Decimal(1)),
    "token": ({"token": 1}, Decimal(1)), "USD": ({"currency_USD": 1}, Decimal(1)),
    "s": ({"time": 1}, Decimal(1)), "ms": ({"time": 1}, Decimal("0.001")),
    "us": ({"time": 1}, Decimal("0.000001")), "min": ({"time": 1}, Decimal(60)),
    "B": ({"data": 1}, Decimal(1)), "KiB": ({"data": 1}, Decimal(1024)),
    "MiB": ({"data": 1}, Decimal(1048576)), "GiB": ({"data": 1}, Decimal(1073741824)),
    "m": ({"length": 1}, Decimal(1)), "mm": ({"length": 1}, Decimal("0.001")),
    "kg": ({"mass": 1}, Decimal(1)), "g": ({"mass": 1}, Decimal("0.001")),
    "N": ({"mass": 1, "length": 1, "time": -2}, Decimal(1)),
}
SCHEMA_URI = "https://json-schema.org/draft/2020-12/schema"


def _number(value):
    require(type(value) in (int, float, Decimal), "expected a finite number")
    result = Decimal(str(value))
    require(result.is_finite(), "expected a finite number")
    return result


def quantity(value):
    """Return canonical magnitude and a dimension vector; no silent unit coercion."""
    if isinstance(value, dict):
        require(set(value) == {"value", "unit"} and value["unit"] in UNITS, "invalid quantity or unit")
        dimension, factor = UNITS[value["unit"]]
        return _number(value["value"]) * factor, dict(dimension)
    return _number(value), {}


def quantity_schema(units, minimum=None, maximum=None):
    require(isinstance(units, list) and units and len(units) == len(set(units)) and
            set(units) <= set(UNITS), "unknown or duplicate quantity units")
    require(all(UNITS[u][0] == UNITS[units[0]][0] for u in units), "incompatible quantity units")
    bounds = {"units": units}
    if minimum is not None:
        bounds["minimum"] = minimum
    if maximum is not None:
        bounds["maximum"] = maximum
    return {"type": "object", "required": ["value", "unit"], "additionalProperties": False,
            "properties": {"value": {"type": "number"}, "unit": {"enum": units}},
            "x-xdg-quantity": bounds}


def _quantity_keyword(validator, specification, instance, schema):
    try:
        magnitude, dimension = quantity(instance)
        require(isinstance(instance, dict) and instance["unit"] in specification["units"],
                "quantity uses an undeclared unit")
        if "minimum" in specification:
            require(magnitude >= _number(specification["minimum"]), "quantity below canonical minimum")
        if "maximum" in specification:
            require(magnitude <= _number(specification["maximum"]), "quantity above canonical maximum")
    except (ValueError, KeyError, TypeError) as exc:
        yield ValidationError(str(exc))


QuantityValidator = validators.extend(Draft202012Validator, {"x-xdg-quantity": _quantity_keyword})


def _deny_external_resource(uri):
    raise NoSuchResource(ref=uri)


LOCAL_REFERENCES_ONLY = ReferenceRegistry(retrieve=_deny_external_resource)


def pointer(document, reference):
    require(isinstance(reference, str) and (reference == "" or reference.startswith("/")), "invalid JSON pointer")
    value = document
    for part in reference.split("/")[1:]:
        require(re.search(r"~(?![01])", part) is None, "invalid JSON pointer escape")
        part = part.replace("~1", "/").replace("~0", "~")
        if isinstance(value, list):
            require(re.fullmatch(r"0|[1-9][0-9]*", part), "invalid array pointer")
            index = int(part)
            require(index < len(value), "array pointer out of bounds")
            value = value[index]
        else:
            require(isinstance(value, dict) and part in value, "unresolved JSON pointer: " + reference)
            value = value[part]
    return value


def _expression(expression, document, depth=0):
    require(depth <= 12, "derived expression nesting limit")
    if type(expression) in (int, float) or (isinstance(expression, dict) and set(expression) == {"value", "unit"}):
        return quantity(expression)
    require(isinstance(expression, dict), "invalid derived expression")
    if set(expression) == {"ref"}:
        return quantity(pointer(document, expression["ref"]))
    require(set(expression) == {"op", "args"} and expression["op"] in
            {"sum", "difference", "product", "ratio", "minimum", "maximum"}, "unknown arithmetic operator")
    args = expression["args"]
    require(isinstance(args, list) and 0 < len(args) <= 32, "invalid arithmetic argument count")
    op = expression["op"]
    require(op not in {"difference", "ratio"} or len(args) == 2, "operator requires two arguments")
    values = [_expression(a, document, depth + 1) for a in args]
    first, dimension = values[0]
    if op in {"sum", "difference", "minimum", "maximum"}:
        require(all(d == dimension for _, d in values), "derived quantity dimension mismatch")
        magnitudes = [v for v, _ in values]
        magnitude = {"sum": lambda: sum(magnitudes, Decimal(0)),
                     "difference": lambda: magnitudes[0] - magnitudes[1],
                     "minimum": lambda: min(magnitudes), "maximum": lambda: max(magnitudes)}[op]()
        return magnitude, dimension
    result, dimensions = first, dict(dimension)
    for magnitude, other in values[1:]:
        if op == "ratio":
            require(magnitude != 0, "division by zero in derived constraint")
            result /= magnitude
        else:
            result *= magnitude
        for name, exponent in other.items():
            dimensions[name] = dimensions.get(name, 0) + exponent * (-1 if op == "ratio" else 1)
            if dimensions[name] == 0:
                del dimensions[name]
    return result, dimensions


def _walk_schema(schema):
    if isinstance(schema, dict):
        yield schema
        for key, value in schema.items():
            if key in {"properties", "$defs", "patternProperties", "dependentSchemas"}:
                for item in value.values():
                    yield from _walk_schema(item)
            elif key in {"allOf", "anyOf", "oneOf", "prefixItems"}:
                for item in value:
                    yield from _walk_schema(item)
            elif key in {"items", "unevaluatedItems", "additionalProperties", "unevaluatedProperties", "contains", "not", "if", "then", "else", "propertyNames", "contentSchema"}:
                yield from _walk_schema(value)


def _check_expression(expression, depth=0, remaining=None):
    remaining = [256] if remaining is None else remaining
    remaining[0] -= 1
    require(depth <= 12 and remaining[0] >= 0, "derived expression complexity limit")
    if type(expression) in (int, float) or (isinstance(expression, dict) and set(expression) == {"value", "unit"}):
        quantity(expression)
        return
    require(isinstance(expression, dict), "invalid derived expression")
    if set(expression) == {"ref"}:
        reference = expression["ref"]
        require(isinstance(reference, str) and (reference == "" or reference.startswith("/")) and
                re.search(r"~(?![01])", reference) is None, "invalid derived reference")
        return
    require(set(expression) == {"op", "args"} and expression["op"] in
            {"sum", "difference", "product", "ratio", "minimum", "maximum"}, "unknown arithmetic operator")
    args = expression["args"]
    require(isinstance(args, list) and 0 < len(args) <= 32, "invalid arithmetic argument count")
    require(expression["op"] not in {"difference", "ratio"} or len(args) == 2, "operator requires two arguments")
    for item in args:
        _check_expression(item, depth + 1, remaining)


def validate_contract(contract):
    require(isinstance(contract, dict) and type(contract.get("schema_version")) is int and
            contract["schema_version"] == 1 and nonblank(contract.get("id")), "invalid contract identity")
    require(isinstance(contract.get("schema"), dict), "contract requires a JSON Schema")
    schema = contract["schema"]
    require(schema.get("$schema", SCHEMA_URI) == SCHEMA_URI, "contract must use JSON Schema 2020-12")
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError as exc:
        raise ValueError("invalid JSON Schema: " + exc.message) from exc
    for row in _walk_schema(schema):
        require("$dynamicRef" not in row and "$dynamicAnchor" not in row, "dynamic references are not supported")
        if "$ref" in row:
            require(isinstance(row["$ref"], str) and row["$ref"].startswith("#/"),
                    "only document-local JSON Schema references are allowed")
            pointer(schema, row["$ref"][1:])
        if "x-xdg-quantity" in row:
            q = row["x-xdg-quantity"]
            require(isinstance(q, dict) and set(q) <= {"units", "minimum", "maximum"}, "invalid quantity schema")
            quantity_schema(q["units"], q.get("minimum"), q.get("maximum"))
            if "minimum" in q:
                _number(q["minimum"])
            if "maximum" in q:
                _number(q["maximum"])
            require("minimum" not in q or "maximum" not in q or q["minimum"] <= q["maximum"],
                    "conflicting quantity bounds")
    owners = contract.get("authorities", [])
    require(isinstance(owners, list), "contract authorities must be an array")
    claimed = {}
    for row in owners:
        require(isinstance(row, dict) and set(row) == {"path", "owner"} and nonblank(row["owner"]), "invalid contract authority")
        # Authority is attached to schema fields, so unresolved claims cannot
        # silently grant ownership over an unmodelled field.
        pointer(schema, row["path"])
        for old_path, owner in claimed.items():
            overlap = row["path"] == old_path or row["path"].startswith(old_path + "/") or old_path.startswith(row["path"] + "/")
            require(not overlap or owner == row["owner"], "conflicting contract authority")
        claimed[row["path"]] = row["owner"]
    constraints = contract.get("constraints", [])
    require(isinstance(constraints, list) and len(constraints) <= 128, "invalid derived constraints")
    ids = set()
    for row in constraints:
        require(isinstance(row, dict) and set(row) <= {"id", "left", "right", "op", "tolerance"} and
                {"id", "left", "right", "op"} <= set(row), "invalid derived relation")
        require(nonblank(row["id"]) and row["id"] not in ids, "duplicate constraint ID")
        ids.add(row["id"])
        require(row["op"] in {"eq", "lt", "le", "gt", "ge"}, "unknown relation operator")
        require(_number(row.get("tolerance", 0)) >= 0, "invalid relation tolerance")
        _check_expression(row["left"])
        _check_expression(row["right"])
    canonical(contract)  # rejects NaN, Infinity and non-JSON values
    return hashlib.sha256(canonical(contract)).hexdigest()


def validate_instance(contract, instance):
    contract_hash = validate_contract(contract)
    canonical(instance)
    errors = []
    validator = QuantityValidator(contract["schema"], registry=LOCAL_REFERENCES_ONLY)
    try:
        for error in validator.iter_errors(instance):
            errors.append({"path": "/" + "/".join(str(p) for p in error.absolute_path), "message": error.message})
    except Unresolvable as exc:
        raise ValueError("contract reference could not be resolved locally") from exc
    except RecursionError as exc:
        raise ValueError("recursive contract validation did not terminate within the supported nesting limit") from exc
    if not errors:
        for constraint in contract.get("constraints", []):
            try:
                left, ld = _expression(constraint["left"], instance)
                right, rd = _expression(constraint["right"], instance)
                require(ld == rd, "derived quantity dimension mismatch")
                tolerance = _number(constraint.get("tolerance", 0))
                op = constraint["op"]
                good = {"eq": lambda: abs(left - right) <= tolerance,
                        "le": lambda: left <= right + tolerance, "lt": lambda: left < right,
                        "ge": lambda: left + tolerance >= right, "gt": lambda: left > right}[op]()
                require(good, "derived relation does not hold")
            except (ValueError, KeyError, TypeError, ArithmeticError) as exc:
                errors.append({"constraint_id": constraint["id"], "message": str(exc)})
    return {"contract_id": contract["id"], "contract_sha256": contract_hash,
            "status": "pass" if not errors else "failed", "errors": errors,
            "instance_sha256": hashlib.sha256(canonical(instance)).hexdigest()}


def _typescript(schema, root, seen=()):
    if schema is True:
        return "unknown"
    if schema is False:
        return "never"
    if "$ref" in schema:
        ref = schema["$ref"]
        require(ref not in seen, "recursive schemas need explicit generated binding support")
        return _typescript(pointer(root, ref[1:]), root, (*seen, ref))
    if "const" in schema:
        require(not isinstance(schema["const"], (dict, list)), "object const binding is unsupported")
        return json.dumps(schema["const"], ensure_ascii=False)
    if "enum" in schema:
        require(all(not isinstance(v, (dict, list)) for v in schema["enum"]), "object enum binding is unsupported")
        return " | ".join(json.dumps(v, ensure_ascii=False) for v in schema["enum"])
    if "oneOf" in schema or "anyOf" in schema:
        return "(" + " | ".join(_typescript(s, root, seen) for s in schema.get("oneOf", schema.get("anyOf"))) + ")"
    if "allOf" in schema:
        return "(" + " & ".join(_typescript(s, root, seen) for s in schema["allOf"]) + ")"
    kind = schema.get("type")
    if isinstance(kind, list):
        return "(" + " | ".join(_typescript({**schema, "type": k}, root, seen) for k in kind) + ")"
    if kind == "object":
        required = set(schema.get("required", []))
        rows = [json.dumps(name, ensure_ascii=False) + ("" if name in required else "?") + ": " + _typescript(value, root, seen)
                for name, value in sorted(schema.get("properties", {}).items())]
        if schema.get("additionalProperties", True) is not False:
            rows.append("[key: string]: unknown")
        return "{ " + "; ".join(rows) + " }"
    if kind == "array":
        require("prefixItems" not in schema, "tuple binding is unsupported")
        return "Array<" + _typescript(schema.get("items", True), root, seen) + ">"
    return {"string": "string", "integer": "number", "number": "number", "boolean": "boolean", "null": "null"}.get(kind, "unknown")


def generated_bindings(contract):
    contract_hash = validate_contract(contract)
    identifier = re.sub(r"[^A-Za-z0-9_]", "_", contract["id"])
    if not re.match(r"[A-Za-z_]", identifier):
        identifier = "Contract_" + identifier
    schema = deepcopy(contract["schema"])
    schema.setdefault("$schema", SCHEMA_URI)
    schema["x-xdg-contract-sha256"] = contract_hash
    schema["x-xdg-constraints"] = deepcopy(contract.get("constraints", []))
    ts = ("// Generated by XDG. Runtime quantities/relations require validate_instance.\n"
          f"// contract-sha256: {contract_hash}\n"
          f"export type {identifier} = {_typescript(contract['schema'], contract['schema'])};\n")
    return {"schema.json": json.dumps(schema, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            "bindings.d.ts": ts}


def write_bindings(contract, output_dir, check=False):
    """Generate or compare deterministic bindings; check mode never overwrites."""
    expected = generated_bindings(contract)
    root = Path(output_dir)
    mismatches = [name for name, content in expected.items()
                  if not (root / name).is_file() or (root / name).read_text(encoding="utf-8") != content]
    if check:
        return {"status": "failed" if mismatches else "pass", "mismatches": mismatches}
    root.mkdir(parents=True, exist_ok=True)
    for name, content in expected.items():
        (root / name).write_text(content, encoding="utf-8")
    return {"status": "pass", "files": [str(root / name) for name in expected]}
