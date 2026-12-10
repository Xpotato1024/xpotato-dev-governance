"""Consequential integration regressions for actual production dispatch."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import tempfile
import time
import unittest

from devgov.core import canonical
from devgov.production import ProductionStore
from devgov.production_host import ProductionExecutor
from devgov.scheduling import build_schedule

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("production_journey", ROOT / "scripts/production_journey.py")
journey = importlib.util.module_from_spec(spec)
spec.loader.exec_module(journey)


class ProductionHostTests(unittest.TestCase):
    def test_checkout_cannot_have_two_target_aliases(self):
        with tempfile.TemporaryDirectory() as temporary:
            registry, control, database, _, authority = journey.prepare(Path(temporary))
            config_path = control / "config.json"
            config = json.loads(config_path.read_text())
            config["targets"]["alias"] = deepcopy(config["targets"]["product"])
            config_path.write_bytes(canonical(config))
            with self.assertRaisesRegex(ValueError, "one production target identity"):
                ProductionExecutor(registry, database, config_path, control / "policy.json", authority.root)

    def test_separate_host_configs_cannot_alias_a_registered_checkout(self):
        with tempfile.TemporaryDirectory() as temporary:
            registry, control, database, _, authority = journey.prepare(Path(temporary))
            config_path = control / "config.json"
            ProductionExecutor(registry, database, config_path, control / "policy.json", authority.root)
            # The same trusted mapping can be reloaded after restart.
            ProductionExecutor(registry, database, config_path, control / "policy.json", authority.root)
            config = json.loads(config_path.read_text())
            config["targets"]["alias"] = config["targets"].pop("product")
            other_config = control / "other-config.json"
            other_config.write_bytes(canonical(config))
            with self.assertRaisesRegex(ValueError, "target|checkout|workspace"):
                ProductionExecutor(registry, database, other_config, control / "policy.json", authority.root)

    def test_outer_model_timeout_keeps_unknown_provider_occupancy(self):
        from test_production_adapter_review import model_fixture
        with tempfile.TemporaryDirectory() as temporary:
            executor, database = model_fixture(Path(temporary))
            config = json.loads(executor.config_path.read_text())
            config["profiles"]["model"]["timeout_s"] = 0.001
            executor.config_path.write_bytes(canonical(config))
            result = executor.run_operation("fixture", "A")
            self.assertTrue(result["executed"])
            self.assertEqual(result["result"]["status"], "timeout")
            self.assertFalse(result["result"]["execution_stopped"])
            with ProductionStore(database) as store:
                self.assertEqual(store.attempts("fixture")[0]["status"], "uncertain_execution")
                self.assertEqual(store.snapshot("fixture")["reservations"][0]["state"], "uncertain_execution")

    def test_actual_parallel_execution_review_and_restart(self):
        with tempfile.TemporaryDirectory() as temporary:
            result = journey.run_journey(Path(temporary))
            self.assertTrue(result["actual_parallel_process_overlap"])
            self.assertFalse(result["program_completion_authorized"])

    def test_planned_eligibility_cannot_grant_execution(self):
        with tempfile.TemporaryDirectory() as temporary:
            registry, control, database, problem, authority = journey.prepare(Path(temporary))
            policy_path = control / "policy.json"
            policy = json.loads(policy_path.read_text())
            policy["grants"] = [p for p in policy["grants"] if p["actor"] != "worker"]
            policy_path.write_bytes(canonical(policy))
            with ProductionStore(database) as store:
                store.import_problem(problem)
                plan = build_schedule(store.snapshot("fixture"))
                store.commit_plan("fixture", plan, expected_version=store.version("fixture"))
            result = ProductionExecutor(registry, database, control / "config.json", policy_path, authority.root).run_operation("fixture", "A")
            self.assertFalse(result["executed"])
            with ProductionStore(database) as store:
                self.assertFalse(store.attempts("fixture"))

    def test_host_profile_cannot_understate_shared_resource_demand(self):
        with tempfile.TemporaryDirectory() as temporary:
            registry, control, database, problem, authority = journey.prepare(Path(temporary))
            for operation in problem["operations"]:
                if operation["phase"] == "verify":
                    operation["modes"][0]["demands"] = {}
            with ProductionStore(database) as store:
                store.import_problem(problem)
                store.commit_plan("fixture", build_schedule(store.snapshot("fixture")), expected_version=store.version("fixture"))
            executor = ProductionExecutor(registry, database, control / "config.json", control / "policy.json", authority.root)
            self.assertFalse(executor.run_operation("fixture", "A")["executed"])

    def test_source_change_invalidates_old_dispatch(self):
        with tempfile.TemporaryDirectory() as temporary:
            registry, control, database, problem, authority = journey.prepare(Path(temporary))
            with ProductionStore(database) as store:
                store.import_problem(problem)
                store.commit_plan("fixture", build_schedule(store.snapshot("fixture")), expected_version=store.version("fixture"))
            (Path(registry.root) / "calculation.py").write_text("def add(a,b): return 0\n")
            executor = ProductionExecutor(registry, database, control / "config.json", control / "policy.json", authority.root)
            self.assertFalse(executor.run_operation("fixture", "A")["executed"])

    def test_authorized_writer_advances_source_and_review_resumes(self):
        with tempfile.TemporaryDirectory() as temporary:
            registry, control, database, problem, authority = journey.prepare(Path(temporary))
            config_path = control / "config.json"
            config = json.loads(config_path.read_text())
            writer = control / "write.py"
            writer.write_text("from pathlib import Path\nPath('calculation.py').write_text('def add(a, b):\\n    return int(a + b)\\n')\n")
            profile = deepcopy(config["profiles"]["check"])
            profile.update(argv=[profile["argv"][0], str(writer)], writes=True,
                           minimum_demands={"worker": 1, "checkout": 1}, observed_events=["artifact_ready"])
            config["profiles"]["write"] = profile
            config_path.write_bytes(canonical(config))
            implementation = deepcopy(problem["operations"][0])
            implementation.update(id="write", phase="implement", produces=["artifact_ready"], task_family="write")
            implementation["modes"][0].update(id="write-mode", profile_id="write", estimate_key="write", writes=True,
                                               workspace_resource="checkout", demands={"worker": 1, "checkout": 1})
            for operation in problem["operations"]:
                if operation["phase"] == "verify":
                    operation["depends_on"] = [{"operation_id": "write", "event": "artifact_ready"}]
            problem["operations"].append(implementation)
            initial_source = problem["orders"][0]["source_sha256"]
            with ProductionStore(database) as store:
                store.import_problem(problem)
            executor = ProductionExecutor(registry, database, config_path, control / "policy.json", authority.root)
            reports = []
            for _ in range(5):
                reports.append(executor.run("fixture", max_seconds=5, max_operations=4, max_parallel=2))
                with ProductionStore(database) as store:
                    snapshot = store.snapshot("fixture")
                if all(op["state"] == "done" for op in snapshot["operations"]):
                    break
                time.sleep(0.1)
            self.assertNotEqual(snapshot["orders"][0]["source_sha256"], initial_source)
            self.assertTrue(all(op["state"] == "done" for op in snapshot["operations"]), [
                (op["id"], op["state"], op.get("blocked_reason")) for op in snapshot["operations"]])
            self.assertIsNone(snapshot["orders"][0]["accepted_at"])
            with ProductionStore(database) as store:
                self.assertEqual(len(store.attempts("fixture", operation_id="write")), 1)


if __name__ == "__main__":
    unittest.main()
