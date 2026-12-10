"""Declared norm coverage and source-bound independent acceptance.

The trusted host chooses the policy, complete request scope and implementers.
This module authenticates acceptance claims; it does not establish that a review
was truthful, that evidence artifacts remain available, or that all norms were
declared. It never changes scoped grants or authorizes product completion.
"""
from copy import deepcopy
import hashlib
import re

from .core import canonical, require
from .continuity import nonblank
from .norm_coverage import IDENTIFIER, catalog_coverage, validate_norm_catalog


MODES = {"mechanical", "independent", "hybrid", "unmapped"}
LANGUAGE = re.compile(r"[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*\Z")
HEX256 = re.compile(r"[0-9a-f]{64}\Z")
NORM_FIELDS = {"statement", "source_ref", "mode", "check_ids", "criteria"}
CRITERION_FIELDS = {"id", "statement", "languages"}
BINDING_FIELDS = {"project_id", "target_id", "revision", "snapshot", "kind", "id",
                  "source_sha256", "stage", "action", "norm_id", "criterion_id",
                  "norm_sha256", "scope_sha256", "implementers_sha256", "languages"}


def _digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def _names(value, label, allow_empty=False):
    require(isinstance(value, list) and (allow_empty or value) and
            all(nonblank(x) for x in value) and len(value) == len(set(value)),
            f"invalid {label}")
    return value


def _identifier(value, label):
    require(isinstance(value, str) and IDENTIFIER.fullmatch(value), f"invalid {label}")


def _languages(value):
    _names(value, "norm criterion languages")
    require(all(LANGUAGE.fullmatch(x) for x in value), "invalid norm criterion language tag")
    return sorted(value)


def validate_norms(policy):
    """Validate the optional extension without claiming prose completeness."""
    require(isinstance(policy, dict), "norm policy must be an object")
    validate_norm_catalog(policy)
    present = {key for key in ("norms", "required_norms") if key in policy}
    if not present:
        return False
    require(present == {"norms", "required_norms"}, "norms and required_norms must be configured together")
    norms, required, stages = policy["norms"], policy["required_norms"], policy.get("required_gates")
    require(isinstance(norms, dict) and isinstance(required, dict), "invalid norm configuration")
    require(isinstance(stages, dict) and stages and all(nonblank(x) for x in stages),
            "norms require declared policy stages")
    for checks in stages.values():
        _names(checks, "declared stage gates", allow_empty=True)
    known_checks = {check for checks in stages.values() for check in checks}
    require(set(required) == set(stages), "required_norms must declare every policy stage exactly")
    for norm_id, norm in norms.items():
        _identifier(norm_id, "norm ID")
        require(isinstance(norm, dict) and set(norm) == NORM_FIELDS, f"invalid norm definition: {norm_id}")
        require(nonblank(norm["statement"]) and nonblank(norm["source_ref"]),
                f"norm statement and source_ref required: {norm_id}")
        require(isinstance(norm["mode"], str) and norm["mode"] in MODES, f"unknown norm mode: {norm_id}")
        checks = _names(norm["check_ids"], "norm check IDs", allow_empty=True)
        require(set(checks) <= known_checks, f"unknown norm check ID: {norm_id}")
        require(isinstance(norm["criteria"], list), f"invalid norm criteria: {norm_id}")
        criterion_ids = set()
        for criterion in norm["criteria"]:
            require(isinstance(criterion, dict) and set(criterion) == CRITERION_FIELDS,
                    f"invalid norm criterion: {norm_id}")
            _identifier(criterion["id"], "norm criterion ID")
            require(criterion["id"] not in criterion_ids and nonblank(criterion["statement"]),
                    f"duplicate or incomplete norm criterion: {norm_id}")
            criterion_ids.add(criterion["id"])
            _languages(criterion["languages"])
        require(bool(checks) == (norm["mode"] in {"mechanical", "hybrid"}),
                f"norm mode and mechanical checks disagree: {norm_id}")
        require(bool(criterion_ids) == (norm["mode"] in {"independent", "hybrid"}),
                f"norm mode and independent criteria disagree: {norm_id}")
    for stage, identifiers in required.items():
        _names(identifiers, "required norm IDs", allow_empty=True)
        require(set(identifiers) <= set(norms), f"unknown required norm ID: {stage}")
    canonical(policy["norms"])
    return True


def _definition_digest(norm_id, definition):
    return _digest({"id": norm_id, "definition": definition})


def norm_definition_sha256(policy, norm_id):
    require(validate_norms(policy) and norm_id in policy["norms"], "unknown norm ID")
    return _definition_digest(norm_id, policy["norms"][norm_id])


def norm_scope_sha256(request):
    paths = _names(request.get("paths", []), "norm request paths", allow_empty=True)
    records = _names(request.get("record_ids", []), "norm request record IDs", allow_empty=True)
    return _digest({"paths": sorted(paths), "record_ids": sorted(records)})


def norm_inventory(policy):
    """Read declared coverage without a trust store or accepting any evidence."""
    if not validate_norms(policy):
        return {"status": "not_configured", "coverage_claim": "none", "coverage": catalog_coverage(policy),
                "norms": {}, "required_norms": {}}
    return {"status": "configured", "coverage": catalog_coverage(policy),
            "coverage_claim": "host_catalog_only" if "norm_catalog" in policy else "declared_norms_only",
            "norms": {norm_id: {**deepcopy(norm), "definition_sha256": _definition_digest(norm_id, norm),
                       "required_stages": sorted(stage for stage, ids in policy["required_norms"].items()
                                                 if norm_id in ids)}
                      for norm_id, norm in sorted(policy["norms"].items())},
            "required_norms": deepcopy(policy["required_norms"])}


def norm_acceptance_binding(policy, request, norm_id, criterion_id):
    """Build the exact signed binding; the caller still performs the review."""
    require(validate_norms(policy), "norm acceptance requires configured norms")
    for key in ("project_id", "target_id", "revision", "snapshot", "stage", "action"):
        require(nonblank(request.get(key)), f"missing norm request binding: {key}")
    require(request["stage"] in policy["required_norms"] and
            norm_id in policy["required_norms"][request["stage"]], "norm is not required for this stage")
    require(request["project_id"] == policy["project_id"] and request["snapshot"] == policy["snapshot"],
            "stale or foreign norm policy binding")
    require(isinstance(request.get("source_sha256"), str) and HEX256.fullmatch(request["source_sha256"]),
            "mandatory norms require an actual candidate source digest")
    implementers = _names(request.get("implementers"), "norm implementers")
    norm = policy["norms"][norm_id]
    criterion = next((row for row in norm["criteria"] if row["id"] == criterion_id), None)
    require(criterion is not None, "unknown norm criterion ID")
    return {**{key: request[key] for key in ("project_id", "target_id", "revision", "snapshot",
                                           "source_sha256", "stage", "action")},
            "kind": "norm_acceptance", "id": f"{norm_id}/{criterion_id}", "norm_id": norm_id,
            "criterion_id": criterion_id, "norm_sha256": _definition_digest(norm_id, norm),
            "scope_sha256": norm_scope_sha256(request), "implementers_sha256": _digest(sorted(implementers)),
            "languages": _languages(criterion["languages"])}


def validate_norm_acceptance_payload(payload):
    require(set(payload) == BINDING_FIELDS | {"actor", "status", "evidence_ref", "evidence_sha256"},
            "invalid norm acceptance payload fields")
    for name in ("norm_id", "criterion_id"):
        _identifier(payload[name], name)
    require(payload["id"] == f"{payload['norm_id']}/{payload['criterion_id']}", "norm acceptance ID mismatch")
    for name in ("stage", "action", "evidence_ref"):
        require(nonblank(payload[name]), f"missing norm acceptance field: {name}")
    for name in ("source_sha256", "norm_sha256", "scope_sha256", "implementers_sha256", "evidence_sha256"):
        require(isinstance(payload[name], str) and HEX256.fullmatch(payload[name]), f"invalid norm digest: {name}")
    require(payload["languages"] == _languages(payload["languages"]), "norm receipt languages must be sorted")
    require(isinstance(payload["status"], str) and payload["status"] in {"accepted", "rejected"},
            "invalid norm acceptance status")


def pending_norm_assessment(policy):
    inventory = norm_inventory(policy)
    return {"status": "not_configured" if inventory["status"] == "not_configured" else "not_evaluated",
            "inventory": inventory, "required_norm_ids": [], "norms": {}, "reasons": []}


def assess_norms(policy, request, authority, gate_results, now, grant_resolver):
    """Assess every mandatory check and criterion, failing closed on extra claims."""
    assessment = pending_norm_assessment(policy)
    reasons, deadlines = assessment["reasons"], []
    receipts = request.get("acceptance_receipts", [])
    try:
        require(isinstance(receipts, list), "norm acceptance receipts must be an array")
        if assessment["status"] == "not_configured":
            require(not receipts, "norm acceptance receipts require configured norms")
            return assessment, deadlines
        coverage = assessment["inventory"]["coverage"]
        if coverage["configuration"] == "catalog":
            reasons.extend(coverage["stages"][request["stage"]]["reasons"])
        required = policy["required_norms"][request["stage"]]
        assessment["required_norm_ids"] = sorted(required)
        expected = {}
        for norm_id in sorted(required):
            norm = policy["norms"][norm_id]
            row = {"mode": norm["mode"], "status": "blocked", "mechanical": {}, "criteria": {}}
            assessment["norms"][norm_id] = row
            for check_id in norm["check_ids"]:
                row["mechanical"][check_id] = ("pass" if gate_results.get(check_id) == "pass" else
                                                "failed" if check_id in gate_results else "missing")
                if row["mechanical"][check_id] != "pass":
                    reasons.append(f"missing or failed norm check: {norm_id}/{check_id}")
            for criterion in norm["criteria"]:
                row["criteria"][criterion["id"]] = {"status": "missing", "languages": _languages(criterion["languages"])}
                expected[(norm_id, criterion["id"])] = row["criteria"][criterion["id"]]
            if norm["mode"] == "unmapped":
                row["status"] = "unmapped"
                reasons.append(f"required norm has no enforcement mapping: {norm_id}")
        if required:
            require(isinstance(request.get("source_sha256"), str) and HEX256.fullmatch(request["source_sha256"]),
                    "mandatory norms require an actual candidate source digest")
            _names(request.get("implementers"), "norm implementers")
        seen = set()
        for envelope in receipts:
            criterion_row = None
            try:
                require(isinstance(envelope, dict) and isinstance(envelope.get("payload"), dict),
                        "invalid norm acceptance envelope")
                payload = envelope["payload"]
                key = (payload.get("norm_id"), payload.get("criterion_id"))
                require(all(isinstance(x, str) for x in key) and key in expected,
                        "unknown or unexpected norm acceptance criterion")
                criterion_row = expected[key]
                require(key not in seen, "duplicate norm acceptance criterion")
                seen.add(key)
                binding = norm_acceptance_binding(policy, request, *key)
                proof = authority.verify_receipt(envelope, {**binding, "status": "accepted",
                    "required_role": "independent_reviewer", "implementers": request["implementers"]}, now)
                grants = grant_resolver({**request, "actor": proof["actor"], "action": "accept"},
                                        request.get("paths", []), request.get("record_ids", []), now)
                require(grants, "norm reviewer has no scoped accept grant")
                criterion_row.update({"status": "accepted", "actor": proof["actor"],
                                      "receipt_sha256": proof["envelope_sha256"],
                                      "evidence_ref": proof["payload"]["evidence_ref"],
                                      "evidence_sha256": proof["payload"]["evidence_sha256"],
                                      "expires_at": proof["expires_at"]})
                deadlines.append(proof["expires_at"])
                deadlines.extend(g["expires_at"] for g in grants if g.get("expires_at"))
            except (ValueError, KeyError, TypeError) as exc:
                reasons.append(str(exc))
                if criterion_row is not None:
                    criterion_row.update(status="invalid", reason=str(exc))
        for (norm_id, criterion_id), row in expected.items():
            if row["status"] == "missing":
                reasons.append(f"missing independent norm acceptance: {norm_id}/{criterion_id}")
        for row in assessment["norms"].values():
            if row["mode"] != "unmapped":
                row["status"] = "pass" if (all(x == "pass" for x in row["mechanical"].values()) and
                    all(x["status"] == "accepted" for x in row["criteria"].values())) else "blocked"
    except (ValueError, KeyError, TypeError) as exc:
        reasons.append(str(exc))
    assessment["status"] = "blocked" if reasons else "pass"
    return assessment, deadlines
