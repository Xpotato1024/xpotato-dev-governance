"""Check the standalone Lean reference and compare three executable L0 functions.

Use the pinned Lean executable. No package manager or network access is needed
after it is installed. The adapter runs repository code and is not an approval
authority. Protect the theorem statements, definitions, this checker and CI.
"""
import argparse
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
FORMAL = ROOT / "formal"
sys.path.insert(0, str(ROOT))
from devgov.core import canonical, require
from devgov.verification import _output_base, source_snapshot

VERSION = "4.19.0"
COMMIT = "6caaee842e9495688c1567e78c0e68dbb96942aa"
THEOREMS = (
    "defaultDeny", "denyOverrides", "denyMonotone", "emptyDenied", "allPaths",
    "pathOrder", "denyPathsMonotone", "noAmplification", "overlapWitness", "overlapComplete",
)
# Pin the reviewed types rendered by #check, independently of proof bodies.
CLAIM_DIGEST = "bf2eeec387a9be832cefdf5beb9867f7a19020903a5e2bfd034df06d68f67e12"
# Bind reviewed definitions as well as theorem types, even if the types stay identical.
REFERENCE_SHA256 = "8e3f4448154fc9c89b8406d7dc7f6f4f7a169775fde57fd3e0a7b9727760f448"
STANDARD_AXIOMS = {"propext", "Quot.sound", "Classical.choice"}

# Enumerate independent Lean outputs. The first pair in each sequence varies
# slowest, as does the first endpoint in the half-open interval comparison.
VECTORS = """
namespace Cases
def bits := [false, true]
def pairs := bits.flatMap fun p => bits.map fun d => (p, d)
def paths : Nat → List (List (Bool × Bool))
  | 0 => [[]]
  | n+1 => pairs.flatMap fun e => (paths n).map fun tail => e :: tail
#eval IO.println (toString (pairs.map fun e => XDG.resolveEffects e.1 e.2))
#eval IO.println (toString (((List.range 4).flatMap paths).map XDG.resolvePaths))
def points : List Int := [-2, -1, 0, 1, 2]
def witnesses : List String :=
  points.flatMap fun a => points.flatMap fun b =>
    points.flatMap fun c => points.map fun d =>
      match XDG.overlapStart a b c d with
      | none => "null"
      | some t => toString t
#eval IO.println ("[" ++ String.intercalate "," witnesses ++ "]")
end Cases
"""


def check_reference(executable):
    for path in (FORMAL, FORMAL / "lean-toolchain", FORMAL / "Policy.lean", ROOT / "scripts/check_formal.py"):
        require(path.resolve() == path and (path.is_dir() if path == FORMAL else path.is_file()),
                "formal verifier inputs must be regular repository paths")
    require((FORMAL / "lean-toolchain").read_text().strip() == f"leanprover/lean4:v{VERSION}",
            "unexpected Lean toolchain")
    require(list(FORMAL.rglob("*.lean")) == [FORMAL / "Policy.lean"],
            "all Lean sources must be explicitly covered")
    raw = (FORMAL / "Policy.lean").read_bytes()
    require(sha256(raw).hexdigest() == REFERENCE_SHA256, "reviewed reference source changed")
    source = raw.decode("utf-8")
    # Conservative source hygiene is additional to checking transitive axioms.
    require(not re.search(r"#|\b(sorry|admit|axiom|native_decide|import|unsafe|set_option|"
                          r"macro|elab|syntax|run_cmd|initialize|extern)\b", source),
            "forbidden Lean directive, dependency or admission")
    require(tuple(re.findall(r"^theorem\s+(\w+)", source, re.M)) == THEOREMS,
            "required theorem set changed")
    version = subprocess.check_output([executable, "-g"], cwd=FORMAL, text=True, timeout=10).strip()
    require(version == COMMIT, f"expected Lean {VERSION} ({COMMIT}), got {version}")
    audit = [f"#{command} XDG.{name}" for command in ("check", "print axioms") for name in THEOREMS]
    run = subprocess.run([executable, "-DwarningAsError=true", "--json", "--stdin"], cwd=FORMAL,
                         input=source + "\n" + "\n".join(audit) + "\n" + VECTORS,
                         capture_output=True, timeout=40, encoding="utf-8")
    require(run.returncode == 0, f"Lean rejected the reference: {(run.stderr + run.stdout)[:2000]}")
    messages = [json.loads(line) for line in run.stdout.splitlines()]
    n = len(THEOREMS)
    require(len(messages) == 2 * n + 3 and all(m["severity"] == "information" for m in messages),
            "missing or unexpected Lean diagnostics")
    statements = [m["data"] for m in messages[:n]]
    require(sha256("\n".join(statements).encode()).hexdigest() == CLAIM_DIGEST,
            "reviewed theorem statements changed")
    axioms = {}
    for name, message in zip(THEOREMS, messages[n:2 * n]):
        line = message["data"]
        if line != f"'XDG.{name}' does not depend on any axioms":
            match = re.fullmatch(rf"'XDG\.{name}' depends on axioms: \[([^\]]+)\]", line)
            require(match and set(match[1].split(", ")) <= STANDARD_AXIOMS,
                    f"unexpected axiom dependency: {line}")
        axioms[name] = line
    return {"reference_sha256": REFERENCE_SHA256, "lean_version": VERSION, "lean_commit": version, "statements": statements,
            "statements_sha256": CLAIM_DIGEST, "print_axioms": axioms}, [
                json.loads(m["data"]) for m in messages[2 * n:]]


def compare(vectors):
    from devgov.l0 import overlap_start, resolve_effects, resolve_paths

    pairs = list(product((False, True), repeat=2))
    paths = [list(row) for n in range(4) for row in product(pairs, repeat=n)]
    ticks = list(product(range(-2, 3), repeat=4))
    effects, sequences, intervals = vectors
    origin = datetime(2000, 1, 1, tzinfo=timezone.utc)

    def timestamp(tick):
        return origin + timedelta(microseconds=tick) if tick is not None else None

    for (permit, deny), expected in zip(pairs, effects, strict=True):
        require(resolve_effects(permit, deny) is expected, f"effect mismatch: {permit}, {deny}")
    for row, expected in zip(paths, sequences, strict=True):
        require(resolve_paths(row) is expected, f"path mismatch: {row}")
    for endpoints, expected in zip(ticks, intervals, strict=True):
        actual = overlap_start(*endpoints)
        require(type(actual) == type(expected) and actual == expected, f"tick mismatch: {endpoints}")
        require(overlap_start(*map(timestamp, endpoints)) == timestamp(expected),
                f"timestamp mismatch: {endpoints}")
    return {"effect_pairs": len(pairs), "path_sequences": len(paths),
            "intervals": len(ticks), "utc_timestamp_intervals": len(ticks)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lean", default="lean", help="Lean executable from the pinned toolchain")
    parser.add_argument("--output", type=Path, help="Save JSON evidence outside tracked source")
    args = parser.parse_args()
    output = args.output.resolve() if args.output else None
    if output:
        _output_base(ROOT, output.parent)
    before = source_snapshot(ROOT)
    report, vectors = check_reference(args.lean)
    report.update(differential_cases=compare(vectors), source=before, status="pass",
                  program_completion_authorized=False,
                  scope="Reference proofs and bounded comparisons only. Python equivalence is unproved.")
    require(before == source_snapshot(ROOT), "source changed during proof checking")
    encoded = canonical(report) + b"\n"
    if output:
        output.write_bytes(encoded)
    sys.stdout.buffer.write(encoded)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(f"formal verification failed: {exc}")
