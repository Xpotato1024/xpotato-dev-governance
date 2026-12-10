"""Check documentation structure and execute the published first-use example.

These checks deliberately do not claim reader comprehension or release approval.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
FENCES = re.compile(r"```[^\n]*\n(.*?)```", re.S)
LINKS = re.compile(r"\[[^\]]*\]\(([^)]+)\)")


def document_pairs(root):
    pairs = [(root / name, root / name.replace(".md", ".ja.md")) for name in
             ("README.md", "AGENTS.md", "CONTRIBUTING.md", "packages/xdg-core/README.md")]
    for path in sorted((root / "docs").rglob("*.md")):
        relative = path.relative_to(root / "docs")
        if relative.parts[0] != "ja":
            pairs.append((path, root / "docs/ja" / relative))
    return pairs


def check_structure(root):
    errors, checked, links = [], [], 0
    pairs = document_pairs(root)
    for english, japanese in pairs:
        for path in (english, japanese):
            if not path.is_file():
                errors.append(f"Missing language counterpart: {path.relative_to(root)}")
                continue
            checked.append(path)
            body = path.read_text(encoding="utf-8")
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
            "errors": errors,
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
