# Your first project

[English](getting-started.md) | [日本語](ja/getting-started.md)

This guide shows one complete use of XDG: define what a small program must do,
run its check, fix a real defect, and keep the result. You will create all files
in a new temporary directory. Your existing projects and global Git settings are
not changed.

The example exports CSV records. The first implementation mishandles commas and
line breaks; the check demonstrates that problem. You then repair the exporter
without changing the check.

## 1. Install XDG and create the example

Use the same Bash terminal for all steps on Linux or Windows through WSL. You need
Python 3.10+, Git, working Python virtual-environment support, and internet access
for the source and Python dependencies. The example does not require Node.js or
a model account.

Run this block. `xdg_demo_dir` keeps the new directory's path. Activating the
virtual environment makes its `xdg` and `python3` commands available in this terminal.

```sh
xdg_demo_dir="$(mktemp -d)"
git clone https://github.com/Xpotato1024/xpotato-dev-governance.git "$xdg_demo_dir/xdg"
python3 -m venv "$xdg_demo_dir/xdg/.venv"
"$xdg_demo_dir/xdg/.venv/bin/python" -m pip install "$xdg_demo_dir/xdg"
source "$xdg_demo_dir/xdg/.venv/bin/activate"
mkdir "$xdg_demo_dir/csv-project"
cd "$xdg_demo_dir/csv-project"
printf 'Example directory: %s\n' "$xdg_demo_dir"
```

The last line prints the directory containing both XDG and `csv-project`.
Your terminal is now inside `csv-project`. Keep it there for the remaining steps.
If creating the virtual environment fails, see the troubleshooting table below
before continuing.

<!-- xdg-example-begin -->

## 2. Create the exporter and its check

The goal is to preserve fields when records are written and read back. The rows
below include Japanese text, a comma inside a field, and a line break inside a
field. The check compares the recovered records with the original records.

Create both files in the example project:

```sh
git init -q
cat > exporter.py <<'PY'
def export_rows(rows):
    return "\n".join(",".join(row) for row in rows) + "\n"
PY

cat > check_csv.py <<'PY'
import csv
import io
from exporter import export_rows

rows = [
    ["name", "note"],
    ["部品A", "red, blue"],
    ["部品B", "first line\nsecond line"],
]
actual = list(csv.reader(io.StringIO(export_rows(rows))))
assert actual == rows, f"CSV fields changed: {actual!r}"
print("CSV round trip: pass")
PY
```

The exporter deliberately joins fields with commas without quoting them. The
check uses Python's CSV reader, so it will detect the altered fields. This defect
is part of the exercise.

## 3. Register the goal and check command

`init` writes the project's initial configuration into `governance/`. It refuses
to replace an existing configuration. The goal and criterion are descriptions;
`--check-argv` supplies the actual command XDG will run.

```sh
xdg --root . init \
  --project-id csv-example \
  --goal 'Export records without changing their fields' \
  --criterion 'Japanese text, commas and line breaks survive a CSV round trip' \
  --check-argv '["python3", "check_csv.py"]'

git add exporter.py check_csv.py .gitignore governance
git -c user.name="XDG Example" -c user.email="xdg-example@example.invalid" \
  commit -qm "Define CSV acceptance check"

xdg --root . validate
xdg --root . plan --stage local
```

The commit records this starting version. The name and email apply only to that
example commit, without changing your Git configuration.

`validate` should return `"status":"pass"`: the configuration is valid.
`plan` should show `python3 check_csv.py` as the check to run. Neither command
has tested the exporter yet.

## 4. Run the check and see why it fails

`verify` runs the registered command and saves its output. The following block
keeps the full JSON result in an ignored directory and prints the fields needed
for this exercise:

```sh
mkdir -p .evidence
xdg_first_exit=0
xdg --root . verify --stage local > .evidence/first-run.json || xdg_first_exit=$?
printf 'Exit code: %s\n' "$xdg_first_exit"
[ "$xdg_first_exit" -eq 1 ]

python3 - <<'PY'
import json
from pathlib import Path
report = json.loads(Path(".evidence/first-run.json").read_text())
check = report["checks"][0]
assert report["status"] == "failed"
assert check["exit_code"] == 1
print("Overall:", report["status"])
print("Check:", check["status"])
print("Failure log:", Path(report["output_dir"]) / check["logs"]["stderr"]["path"])
PY
```

Expected result:

```text
Exit code: 1
Overall: failed
Check: failed
```

The last printed path points to the check's error log. It contains
`CSV fields changed` and the incorrectly reconstructed rows.
A failing check at this step is the expected result: XDG has preserved evidence
of a behavior the implementation does not yet satisfy.

## 5. Repair the exporter and run the same check

Replace only `exporter.py`. Python's CSV writer quotes commas and line breaks
correctly. Keep `check_csv.py` unchanged so the repair is measured against the
same requirement.

```sh
cat > exporter.py <<'PY'
import csv
import io


def export_rows(rows):
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerows(rows)
    return output.getvalue()
PY

git add exporter.py
git -c user.name="XDG Example" -c user.email="xdg-example@example.invalid" \
  commit -qm "Preserve CSV fields"

xdg --root . verify --stage local > .evidence/fixed-run.json
python3 - <<'PY'
import json
from pathlib import Path
report = json.loads(Path(".evidence/fixed-run.json").read_text())
assert report["status"] == "pass"
assert report["program_completion_authorized"] is False
print("Overall:", report["status"])
print("Check:", report["checks"][0]["status"])
print("Completion authorized:", report["program_completion_authorized"])
print("Saved report:", report["report_path"])
PY
```

<!-- xdg-example-end -->

Expected result:

```text
Overall: pass
Check: pass
Completion authorized: False
```

The saved report identifies the checked source, command, result and logs.
`Completion authorized: False` is expected. A successful local check is evidence;
this example has not configured an independent reviewer or authority to close a
development target.

## 6. Understand what you now have

| Location in `csv-project` | Purpose |
| --- | --- |
| `exporter.py` | The implementation you repaired |
| `check_csv.py` | The unchanged behavior check |
| `governance/` | The registered goal, criterion and check configuration |
| `.evidence/first-run.json` and `.evidence/fixed-run.json` | The failed and successful local results |
| `.evidence/verification/` | The complete reports and captured command logs |

These cases demonstrate the selected CSV requirement; they do not establish
complete CSV support. For a real project, choose checks that cover its actual
requirements, and have their coverage and results reviewed.

Read [How the pieces fit together](concepts.md) for the difference between
execution, acceptance and completion. To resume work automatically, continue to
[Local controller](local-host.md); that setup adds saved work state, permissions
and trusted review evidence. To keep using manual checks, see the
[Standalone workflow](standalone-workflow.md).

## If a step does not work

| What you see | What to check |
| --- | --- |
| Python reports that `venv` or `ensurepip` is unavailable | On Debian/Ubuntu, install the matching `python3-venv` package, then rerun the virtual-environment step. An already installed `uv` can instead create it with `uv venv --seed "$xdg_demo_dir/xdg/.venv"`. |
| `init` reports that project governance already exists | You have already initialized that directory. Continue with its existing files, or restart step 1 to create a new temporary example. |
| A Node/npm check appears | You are probably verifying XDG's own source checkout. Run `cd "$xdg_demo_dir/csv-project"` and use the example's `--root .`. |
| Verification exits with code 2 or reports invalid configuration | This is a setup error rather than the intended CSV failure. Read the JSON error and check that all earlier commands completed in the same terminal and directory. |
| Verification reports that source changed during the run | Finish edits or stop other writes to this example, then run the check again against a stable source. |

