"""Check a host's independent list of mandatory norms against its stage mappings.

The catalog comes exclusively from the trusted policy. The optional framework
comparison is a read-only audit of two explicit source sections. It never
selects the policy, assigns authority or changes an action's requirements.
"""
import re

from .continuity import nonblank
from .core import require


IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")
PRINCIPLE = re.compile(r"P[0-9]+\Z")
CATALOG_FIELDS = {"source_ref", "statement", "required_stages"}


def _stages(stages):
    require(isinstance(stages, list) and stages and all(nonblank(s) for s in stages)
            and len(stages) == len(set(stages)), "invalid norm catalog required_stages")
    return sorted(stages)


def validate_norm_catalog(policy):
    """Reject malformed catalogs, including attempts to use an empty baseline."""
    if "norm_catalog" not in policy:
        return
    require("norms" in policy and "required_norms" in policy and isinstance(policy.get("required_gates"), dict),
            "norm_catalog requires norms, required_norms and required_gates")
    catalog = policy["norm_catalog"]
    require(isinstance(catalog, dict) and catalog, "norm_catalog must be a nonempty object")
    for norm_id, entry in catalog.items():
        require(isinstance(norm_id, str) and IDENTIFIER.fullmatch(norm_id), "invalid norm catalog ID")
        require(isinstance(entry, dict) and set(entry) == CATALOG_FIELDS and
                nonblank(entry["source_ref"]) and nonblank(entry["statement"]),
                f"invalid norm catalog entry: {norm_id}")
        require(set(_stages(entry["required_stages"])) <= set(policy["required_gates"]),
                f"unknown norm catalog stage: {norm_id}")


def _configuration(policy):
    return "catalog" if "norm_catalog" in policy else "norms_only" if "norms" in policy else "none"


def catalog_coverage(policy):
    """Compare each stage in a validated policy. No evidence is accepted here."""
    result = {"configuration": _configuration(policy), "status": "not_configured", "stages": {}, "reasons": []}
    if "norm_catalog" not in policy:
        return result
    catalog = policy["norm_catalog"]
    for stage, required in sorted(policy["required_norms"].items()):
        expected = {key for key, entry in catalog.items() if stage in entry["required_stages"]}
        actual = set(required)
        reasons = []
        for key in sorted(actual - expected):
            reasons.append(f"required norm outside catalog scope: {stage}/{key}")
        for key in sorted(expected):
            if key not in actual:
                reasons.append(f"catalog norm omitted from required_norms: {stage}/{key}")
            norm = policy["norms"].get(key)
            if norm is None:
                reasons.append(f"missing catalog norm definition: {stage}/{key}")
                continue
            for field in ("source_ref", "statement"):
                if catalog[key][field] != norm[field]:
                    reasons.append(f"catalog {field} mismatch: {stage}/{key}")
            if norm["mode"] == "unmapped":
                reasons.append(f"unmapped catalog norm: {stage}/{key}")
            for check in sorted(set(norm["check_ids"]) - set(policy["required_gates"][stage])):
                reasons.append(f"catalog norm check missing from stage gates: {stage}/{key}/{check}")
        result["stages"][stage] = {"status": "blocked" if reasons else "pass",
                                   "expected_ids": sorted(expected), "required_ids": sorted(actual),
                                   "reasons": reasons}
        result["reasons"].extend(reasons)
    result["status"] = "blocked" if result["reasons"] else "pass"
    return result


def _framework_entries(framework):
    require(isinstance(framework, dict), "framework must be an object")
    principles, documentation = framework.get("principles"), framework.get("documentation")
    require(isinstance(principles, list) and principles, "missing framework principles")
    require(isinstance(documentation, dict) and documentation, "missing framework documentation norms")
    entries = {}
    for item in principles:
        require(isinstance(item, dict) and nonblank(item.get("id")) and PRINCIPLE.fullmatch(item["id"])
                and IDENTIFIER.fullmatch(item["id"]) and nonblank(item.get("statement")),
                "invalid framework principle")
        key = item["id"]
        require(key not in entries, f"duplicate framework principle: {key}")
        # Registry.resolve_ref addresses dictionary components only. Select a
        # principle by its stable ID in this list, never by its array position.
        entries[key] = {"source_ref": "framework#/principles", "statement": item["statement"]}
    for name, statement in documentation.items():
        key = f"documentation.{name}"
        require(nonblank(name) and IDENTIFIER.fullmatch(key) and nonblank(statement),
                "invalid framework documentation norm")
        entries[key] = {"source_ref": f"framework#/documentation/{name}", "statement": statement}
    return entries


def framework_norm_catalog(framework, required_stages):
    """Project principle and documentation text for explicit adoption by the host."""
    stages = _stages(required_stages)
    return {key: {**row, "required_stages": stages.copy()} for key, row in sorted(_framework_entries(framework).items())}


def compare_framework_catalog(policy, framework):
    """Audit the selected source text without importing any candidate authority.

    Only P<number> and documentation.* IDs belong to this projection. A host
    may track additional obligations unrelated to these two sections.
    """
    from .norms import validate_norms
    validate_norms(policy)
    sources = _framework_entries(framework)
    catalog = policy.get("norm_catalog", {})
    saved = {key for key in catalog if PRINCIPLE.fullmatch(key) or key.startswith("documentation.")}
    matched = saved & sources.keys()
    report = {"configuration": _configuration(policy), "source_ids": sorted(sources),
              "missing_ids": sorted(sources.keys() - saved), "stale_ids": sorted(saved - sources.keys())}
    for field in ("source_ref", "statement"):
        report[field + "_mismatches"] = sorted(key for key in matched if sources[key][field] != catalog[key][field])
    reasons = [f"framework catalog {issue}: {key}" for issue in (
        "missing_ids", "stale_ids", "source_ref_mismatches", "statement_mismatches") for key in report[issue]]
    report["reasons"] = reasons
    report["status"] = ("blocked" if reasons else "pass") if catalog else "not_configured"
    return report
