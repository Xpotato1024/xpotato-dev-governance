import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from devgov.core import Registry
from devgov.project import initialize_project


ROOT = Path(__file__).resolve().parents[1]


class ProjectTests(unittest.TestCase):
    def test_initialization_preserves_explicit_scope_without_inheriting_delegation(self):
        with tempfile.TemporaryDirectory() as path:
            root = Path(path)
            result = initialize_project(root, "sample", "Export a valid CSV", "Export and re-import real UTF-8 rows", ["python3", "-m", "unittest"])
            registry = Registry(root)
            self.assertEqual(result["snapshot"], registry.snapshot)
            self.assertEqual(registry.continuity["obligations"][0]["criteria"][0]["statement"], "Export and re-import real UTF-8 rows")
            self.assertNotIn("ADR-003", registry.records)
            self.assertNotIn("ADR-004", registry.records)
            self.assertEqual(registry.project["checks"]["CHK-PROJECT"]["argv"], ["python3", "-m", "unittest"])
            with self.assertRaisesRegex(ValueError, "already exists"):
                initialize_project(root, "other", "new", "new", ["true"])
            self.assertEqual(Registry(root).snapshot, registry.snapshot)
            self.assertIn(".evidence/", (root / ".gitignore").read_text())

    def test_actual_cli_initializes_new_root_without_existing_registry(self):
        with tempfile.TemporaryDirectory() as path:
            result = subprocess.run([sys.executable, "-m", "devgov", "--root", path, "init",
                "--project-id", "sample", "--goal", "Working exporter", "--criterion", "Real round trip",
                "--check-argv", json.dumps([sys.executable, "-c", "print('verified fixture')"])],
                cwd=ROOT, capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["status"], "initialized")
            self.assertTrue((Path(path)/"governance/continuity.json").is_file())
