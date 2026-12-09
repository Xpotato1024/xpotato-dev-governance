"""XDG consumes its own typed contract and verifies generated bindings."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from devgov.core import Registry, read_json
from devgov.contracts import validate_instance, write_bindings

registry = Registry(ROOT)
contract = registry.contracts["execution-budget"]
bindings = write_bindings(contract, ROOT / "generated/execution-budget", check=True)
results = []
for name, stage in registry.project["stages"].items():
    value = {"stage": name,
             "check_total": {"value": sum(registry.project["checks"][key]["timeout_s"] for key in stage["checks"]), "unit": "s"},
             "stage_budget": {"value": stage["budget_s"], "unit": "s"},
             "context_bytes": {"value": registry.project["budgets"]["default_context_bytes"], "unit": "B"},
             "max_candidates": registry.project["budgets"]["max_reconcile_candidates"]}
    results.append({"stage": name, **validate_instance(contract, value)})
print(json.dumps({"bindings": bindings, "stages": results}, ensure_ascii=False))
raise SystemExit(0 if bindings["status"] == "pass" and all(row["status"] == "pass" for row in results) else 1)
