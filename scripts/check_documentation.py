"""Check documentation structure and execute the published first-use example.

These checks deliberately do not claim reader comprehension or release approval.
"""
import argparse
from collections import Counter
import hashlib
from inspect import signature
from itertools import product
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unicodedata
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
FENCES = re.compile(r"```[^\n]*\n(.*?)```", re.S)
LINKS = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
# Keep the original uppercase namespace. Mixed-case names start with a
# number in this registry, so ordinary phrases such as "cap-based" stay valid.
INTERNAL_HISTORY_IDS = re.compile(
    r"(?<![A-Za-z0-9_])(?:(?:OBL-|CAP-|(?i:obl-|cap-)(?=[0-9]))"
    r"[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*|(?i:AC)[0-9]+)(?![A-Za-z0-9_])", re.ASCII)


def normalize_history_ids(line):
    """Normalize compatibility forms and dash punctuation for lint only."""
    return "".join("-" if unicodedata.category(c) == "Pd" or c == "\u2212" else c
                   for c in unicodedata.normalize("NFKC", line))


def document_pairs(root):
    pairs = [(root / name, root / name.replace(".md", ".ja.md")) for name in
             ("README.md", "AGENTS.md", "CONTRIBUTING.md", "SECURITY.md", "packages/xdg-core/README.md")]
    names = {Path("implementation-status.md")}
    for path in (root / "docs").rglob("*.md"):
        relative = path.relative_to(root / "docs")
        if relative.parts[0] == "ja":
            relative = Path(*relative.parts[1:])
        names.add(relative)
    for relative in sorted(names):
        pairs.append((root / "docs" / relative, root / "docs/ja" / relative))
    return pairs


def document_audience(relative):
    """Use the reading path, not a candidate's self-declared exemption."""
    if relative.as_posix() in {"AGENTS.md", "AGENTS.ja.md", "CONTRIBUTING.md", "CONTRIBUTING.ja.md"}:
        return "maintainer"
    parts = relative.parts
    if parts[:1] == ("docs",):
        parts = parts[1:]
        if parts[:1] == ("ja",):
            parts = parts[1:]
        if parts[:1] == ("maintainers",):
            return "maintainer"
    return "public"


def check_audience(relative, body):
    """Catch project-history references; do not claim to assess comprehension.

    Explicit fenced API examples may contain real protocol identifiers. Inline
    code is still public prose: formatting an unexplained history ID is not an
    exemption. Other canonical IDs (such as POL, CON and ADR) are not banned.
    """
    if document_audience(relative) != "public":
        return []
    # Preserve line numbers in diagnostics after removing fenced examples.
    prose = FENCES.sub(lambda match: "\n" * match.group(0).count("\n"), body)
    errors = []
    for number, line in enumerate(prose.splitlines(), 1):
        # NFKC may turn an adjacent full-width letter into an ASCII word character.
        identifiers = sorted(set(INTERNAL_HISTORY_IDS.findall(line)).union(
            INTERNAL_HISTORY_IDS.findall(normalize_history_ids(line))))
        if identifiers:
            errors.append(
                f"Internal development reference in public guide: {relative}:{number}: "
                f"{', '.join(identifiers)}; explain the current behavior or move "
                "development history to docs/maintainers/")
    return errors


def public_entries():
    """Enumerate registrations without parsing commands or starting any server."""
    from devgov import core, mcp

    def commands(parser, prefix):
        for arg in parser._actions:
            if isinstance(arg, argparse._SubParsersAction):
                for name, child in arg.choices.items():
                    yield from commands(child, f"{prefix} {name}")
                return
            if arg.dest == "action" and not arg.option_strings:
                yield from (f"{prefix} {name}" for name in arg.choices)
                return
        yield prefix

    parser, _ = core._build_parser()
    entries = set(commands(parser, parser.prog))
    entries.update(f"{parser.prog} {flag}" for arg in parser._actions
                   if isinstance(arg, core._Version) for flag in arg.option_strings)
    entries.add(mcp._build_parser().prog)
    # Each MCP registration switch is boolean. Include tools hidden by default.
    for flags in product((False, True), repeat=len(signature(mcp.tools).parameters)):
        entries.update(tool["name"] for tool in mcp.tools(*flags))
    return entries


def check_inventory(relative, body, expected):
    begin, end = "<!-- inventory -->", "<!-- /inventory -->"
    body = FENCES.sub("", body)
    if body.count(begin) != 1 or body.count(end) != 1 or body.index(begin) > body.index(end):
        return [f"Missing or invalid inventory section: {relative}"]
    rows = body.split(begin)[1].split(end)[0]
    # Remove header/separator pairs only. A plain-text data row is malformed.
    rows = re.sub(r"^\|.+\|\n\|[ :|-]+\|$", "", rows, flags=re.M)
    counts, errors = Counter(), []
    for row in rows.splitlines():
        row = row.strip()
        if not row or row.startswith("### "):
            continue
        cells = [cell.strip() for cell in row.removeprefix("|").removesuffix("|").split("|")]
        if (len(cells) != 6 or not all(cells) or not LINKS.search(cells[-1])
                or not re.fullmatch(r"`[^`]+`(?:\s+`[^`]+`)*", cells[0])):
            errors.append(f"Invalid inventory row: {relative}: {cells[0]}")
            continue
        counts.update(re.findall(r"`([^`]+)`", cells[0]))
    for name in sorted(expected | counts.keys()):
        required = int(name in expected)
        if counts[name] != required:
            errors.append(f"Inventory mismatch: {relative}: {name} expected {required}, found {counts[name]}")
    return errors


def check_structure(root):
    errors, checked, links, audiences = [], [], 0, {}
    pairs = document_pairs(root)
    entries = public_entries()
    for english, japanese in pairs:
        for path in (english, japanese):
            if not path.is_file():
                errors.append(f"Missing language counterpart: {path.relative_to(root)}")
                continue
            checked.append(path)
            body = path.read_text(encoding="utf-8")
            relative = path.relative_to(root)
            audiences[str(relative)] = document_audience(relative)
            errors.extend(check_audience(relative, body))
            if relative.as_posix() in {"docs/implementation-status.md", "docs/ja/implementation-status.md"}:
                errors.extend(check_inventory(relative, body, entries))
            if body.count("```") % 2:
                errors.append(f"Unbalanced code fence: {path.relative_to(root)}")
            for target in LINKS.findall(FENCES.sub("", body)):
                target = target.split(' "', 1)[0].strip("<>")
                url = urlsplit(target)
                if url.scheme or url.netloc or not url.path:
                    continue
                links += 1
                if not (path.parent / unquote(url.path)).exists():
                    errors.append(f"Missing relative link: {path.relative_to(root)} -> {target}")
        if english.is_file() and japanese.is_file():
            if FENCES.findall(english.read_text()) != FENCES.findall(japanese.read_text()):
                errors.append(f"Different executable examples: {english.relative_to(root)}")
    return {"language_pairs": len(pairs), "files": len(checked), "relative_links": links,
            "errors": errors, "audiences": audiences,
            "source_sha256": {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
                              for p in checked}}


def published_session(path):
    body = path.read_text(encoding="utf-8")
    begin, end = "<!-- xdg-example-begin -->", "<!-- xdg-example-end -->"
    if body.count(begin) != 1 or body.count(end) != 1:
        raise ValueError("First-use guide must delimit exactly one executable session")
    section = body.split(begin, 1)[1].split(end, 1)[0]
    blocks = re.findall(r"```(?:sh|bash)\n(.*?)```", section, re.S)
    if not blocks:
        raise ValueError("Published first-use session is empty")
    return "set -eu\n" + "\n".join(blocks)


def run_example(root, consumer_bin):
    script = published_session(root / "docs/getting-started.md")
    if script != published_session(root / "docs/ja/getting-started.md"):
        raise ValueError("First-use sessions differ across languages")
    consumer_bin = Path(consumer_bin).resolve()
    if not (consumer_bin / "xdg").is_file():
        raise ValueError("Installed consumer xdg executable is required")
    environment = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    environment["PATH"] = str(consumer_bin) + os.pathsep + environment.get("PATH", "")
    with tempfile.TemporaryDirectory(prefix="xdg-published-guide-") as temporary:
        result = subprocess.run(["bash"], input=script, text=True, capture_output=True,
                                cwd=temporary, env=environment, timeout=35)
        if result.returncode:
            raise RuntimeError(f"Published guide failed ({result.returncode}):\n"
                               f"{result.stdout[-3000:]}\n{result.stderr[-3000:]}")
        first = json.loads((Path(temporary) / ".evidence/first-run.json").read_text())
        fixed = json.loads((Path(temporary) / ".evidence/fixed-run.json").read_text())
        if not (first["status"] == "failed" and fixed["status"] == "pass"
                and fixed["program_completion_authorized"] is False):
            raise ValueError("Published guide did not demonstrate failure, correction and bounded success")
    return {"status": "pass", "source": "docs/getting-started.md fenced shell session",
            "script_sha256": hashlib.sha256(script.encode()).hexdigest(),
            "observed": ["check_failed", "implementation_corrected", "check_passed",
                         "completion_not_authorized"]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--consumer-bin", type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    report = check_structure(root)
    diagrams = subprocess.run([sys.executable, str(root / "scripts/render_diagrams.py"), "--check"],
                              cwd=root, capture_output=True, text=True, timeout=15)
    if diagrams.returncode:
        report["errors"].append("Diagram check failed: " + diagrams.stdout[-2000:] + diagrams.stderr[-2000:])
    report["diagrams_current"] = diagrams.returncode == 0
    report["first_use_example"] = {"status": "not_run"}
    if args.consumer_bin and not report["errors"]:
        report["first_use_example"] = run_example(root, args.consumer_bin)
    report.update({"status": "failed" if report["errors"] else "pass",
                   "reader_acceptance": False, "program_completion_authorized": False})
    print(json.dumps(report, ensure_ascii=False))
    return bool(report["errors"])


if __name__ == "__main__":
    raise SystemExit(main())
