"""Build/install XDG and exercise a real independent consumer and MCP process."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import venv

ROOT = Path(__file__).resolve().parents[1]


def run(argv, cwd, timeout=60, input=None):
    result = subprocess.run(argv, cwd=cwd, text=True, input=input, capture_output=True,
                            timeout=timeout, env={k:v for k,v in os.environ.items() if k != "PYTHONPATH"})
    if result.returncode:
        raise RuntimeError(f"{argv!r}: {result.returncode}\n{result.stdout[-3000:]}\n{result.stderr[-5000:]}")
    return result.stdout


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=".evidence/product-acceptance.json")
    args = parser.parse_args()
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="xdg-installed-acceptance-") as temporary:
        base = Path(temporary)
        wheel_dir = base / "wheels"
        wheel_dir.mkdir()
        run([sys.executable, "-m", "pip", "wheel", "--no-deps", "--no-build-isolation", "--wheel-dir", str(wheel_dir), str(ROOT)], base)
        wheel = next(wheel_dir.glob("xpotato_dev_governance-*.whl"))
        environment = base / "venv"
        # The invoking installer supplies pip and dependencies below. Creating
        # this consumer does not require Debian's optional ensurepip package.
        venv.EnvBuilder(with_pip=False, system_site_packages=True).create(environment)
        python = environment / "bin" / "python"
        # Install a separate copy of XDG; reuse already installed dependencies.
        # The dependency path is deliberately the invoking environment's site-packages,
        # never this repository. --ignore-installed ensures this wheel wins over it.
        import site
        dependency_paths = [p for p in site.getsitepackages() if Path(p).resolve() != ROOT]
        destination = next((environment / "lib").glob("python*/site-packages"))
        (destination / "xdg-acceptance-dependencies.pth").write_text("\n".join(dependency_paths) + "\n")
        run([str(python), "-m", "pip", "install", "--no-deps", "--no-index", "--ignore-installed", str(wheel)], base)
        module = run([str(python), "-c", "import devgov; print(devgov.__file__)"], base).strip()
        assert Path(module).resolve().is_relative_to(environment), module
        offline_tokenizer = json.loads(run([str(python), str(ROOT / "scripts/offline_tokenizer_journey.py"),
                                           str(base / "offline-tokenizer")], base, timeout=25))
        assert offline_tokenizer["status"] == "pass" and offline_tokenizer["network_attempts"] == []
        journey = json.loads(run([str(python), str(ROOT / "scripts/installed_journey.py"),
                                  str(base / "project"), str(base / "control")], base, timeout=60))
        production = json.loads(run([str(python), str(ROOT / "scripts/production_journey.py"),
                                     str(base / "production")], base, timeout=25))
        assert production["status"] == "pass" and production["actual_parallel_process_overlap"]
        messages = [{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18"}},
                    {"jsonrpc":"2.0","method":"notifications/initialized"},
                    {"jsonrpc":"2.0","id":2,"method":"tools/list"}]
        output = run([str(environment / "bin" / "xdg-mcp"), "--root", str(base / "project")], base,
                     input="".join(json.dumps(m)+"\n" for m in messages))
        responses = [json.loads(line) for line in output.splitlines()]
        assert [x['id'] for x in responses] == [1,2]
        assert any(t["name"] == "xdg_reconcile" for t in responses[1]["result"]["tools"])
        documentation = json.loads(run([str(python), str(ROOT / "scripts/check_documentation.py"),
                                        "--consumer-bin", str(environment / "bin")], base, timeout=50))
        assert documentation["status"] == "pass"
        assert documentation["first_use_example"]["status"] == "pass"
        report = {"schema_version":1,"status":"pass","wheel":wheel.name,
                  "dependency_install":"existing dependencies reused; XDG wheel installed separately",
                  "offline_tokenizer":offline_tokenizer,
                  "journey":journey,"production_journey":production,"installed_mcp_stdio":"pass",
                  "published_documentation":documentation,"duration_s":time.monotonic()-started}
    path = Path(args.output)
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps(report,ensure_ascii=False))


if __name__ == "__main__":
    main()
