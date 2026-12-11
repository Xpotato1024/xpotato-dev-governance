"""Public guides must not depend on XDG's internal development history."""
from pathlib import Path
import tempfile
import unittest

from scripts.check_documentation import check_audience, check_inventory, check_structure, public_entries


class DocumentationAudienceTests(unittest.TestCase):
    def test_reported_history_leak_is_rejected_in_both_languages(self):
        cases = [
            ("docs/implementation-status.md", "The old OBL-008 receipt lacked AC2.\n"),
            ("docs/ja/implementation-status.md", "旧OBL-008の受け入れにはAC2もありませんでした。\n"),
            ("README.md", "Scheduling is now part of `CAP-14` / OBL-011.\n"),
        ]
        for name, text in cases:
            with self.subTest(name=name):
                errors = check_audience(Path(name), "# Guide\n\n" + text)
                self.assertEqual(len(errors), 1)
                self.assertIn(name + ":3:", errors[0])
                self.assertIn("docs/maintainers/", errors[0])

    def test_case_and_unicode_dash_variants(self):
        for name in ("README.md", "docs/ja/guide.md"):
            for text in ("obl-008", "Cap\u201014", "cap\u201116", "OBL\u2212008",
                         "ＯＢＬ－００８", "ａｃ２", "old cap\u201314", "ＡOBL-008", "CAP-ALPHA", "ObL-001-ac1"):
                with self.subTest(name=name, text=text):
                    errors = check_audience(Path(name), "# Guide\n\n" + text + "\n")
                    self.assertEqual(len(errors), 1)
                    self.assertIn(name + ":3:", errors[0])
            self.assertEqual(check_audience(Path(name), "capacity / AC voltage / CON-001 / cap-based / cap-and-trade"), [])
        self.assertEqual(check_audience(Path("docs/guide.md"),
                         ' ```json\n{"id":"ｏｂｌ－００１"}\n```\n'), [])

    def test_explicit_protocol_example_remains_supported(self):
        body = '# Receipt format\n\n```json\n{"kind": "obligation", "id": "OBL-001"}\n```\n'
        self.assertEqual(check_audience(Path("docs/policy-contracts.md"), body), [])
        errors = check_audience(Path("docs/policy-contracts.md"), body + "Old `CAP-13` evidence.\n")
        self.assertEqual(len(errors), 1)
        self.assertIn(":6: CAP-13;", errors[0])

    def test_maintainer_reading_paths_preserve_auditable_history(self):
        for name in ("docs/maintainers/development-acceptance.md",
                     "docs/ja/maintainers/development-audit.md", "AGENTS.md", "CONTRIBUTING.ja.md"):
            with self.subTest(name=name):
                self.assertEqual(check_audience(Path(name), "OBL-008 / CAP-13 / AC2\n"), [])

    def test_public_page_cannot_exempt_itself_by_claiming_audience(self):
        body = "<!-- audience: maintainer -->\nOld OBL-008 was accepted.\n"
        self.assertTrue(check_audience(Path("docs/guide.md"), body))
        self.assertTrue(check_audience(Path("docs/not-maintainers/guide.md"), body))

    def test_rule_does_not_ban_other_canonical_record_ids(self):
        body = "Use `xdg record CON-001` to inspect the contract; POL-001 and ADR-002 are canonical records.\n"
        self.assertEqual(check_audience(Path("docs/context.md"), body), [])

    def test_inventory_requires_each_registration_once_in_each_language(self):
        names = public_entries()
        self.assertTrue({"xdg --version", "xdg-mcp", "xdg production accept-order", "xdg_ingest"} <= names)
        entries = " ".join(f"`{name}`" for name in sorted(names))
        table = ("<!-- inventory -->\n| Entry | Effect | Setup | Evidence | Limit | Guide |\n"
                 "| --- | --- | --- | --- | --- | --- |\n"
                 f"| {entries} | read | DB | result | local | [guide](README.md) |\n<!-- /inventory -->")
        for relative in ("docs/implementation-status.md", "docs/ja/implementation-status.md"):
            self.assertEqual(check_inventory(relative, table, names), [])
            for old, new, reason in [
                    ("`xdg production accept-order`", "", "xdg production accept-order expected 1, found 0"),
                    ("`xdg_ingest`", "`xdg_ingest` `xdg_ingest`", "xdg_ingest expected 1, found 2"),
                    ("`xdg plan`", "`xdg plan` `xdg stale`", "xdg stale expected 0, found 1"),
                    ("<!-- /inventory -->", "  `xdg plan` | read | DB | result | local | [guide](README.md)\n<!-- /inventory -->",
                     "xdg plan expected 1, found 2"),
                    ("| result |", "| |", "Invalid inventory row"),
                    ("[guide](README.md)", "guide", "Invalid inventory row")]:
                with self.subTest(relative=relative, field=old):
                    errors = check_inventory(relative, table.replace(old, new), names)
                    self.assertTrue(any(relative in e and reason in e for e in errors), errors)

    def test_structure_check_enforces_audience_and_finds_japanese_only_pages(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("README", "AGENTS", "CONTRIBUTING", "SECURITY", "packages/xdg-core/README"):
                for suffix in (".md", ".ja.md"):
                    path = root / (name + suffix)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text("# Entry\n", encoding="utf-8")
            path = root / "docs/ja/implementation-status.md"
            path.parent.mkdir(parents=True)
            path.write_text("旧OBL-008はAC2なしで受け入れられました。\n", encoding="utf-8")
            report = check_structure(root)
            self.assertIn("Missing or invalid inventory section: docs/ja/implementation-status.md", report["errors"])
            self.assertIn("Missing language counterpart: docs/implementation-status.md", report["errors"])
            self.assertTrue(any("docs/ja/implementation-status.md:1:" in error for error in report["errors"]))
            self.assertEqual(report["audiences"]["docs/ja/implementation-status.md"], "public")


if __name__ == "__main__":
    unittest.main()
