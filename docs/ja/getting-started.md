# はじめてのプロジェクト

[English](../getting-started.md) | [日本語](getting-started.md)

このページでは、小さなプログラムの目標を定め、検証を実行し、実際の不具合を修正して結果を残すところまでを体験します。
ファイルはすべて新しい一時ディレクトリに作ります。既存のプロジェクトや、Gitの全体設定は変更しません。

題材はCSVの出力です。最初の実装は、項目に含まれるカンマと改行を誤って扱います。
検証でその問題を確認した後、検証内容を変えずに出力機能を修正します。

## 1. XDGを導入し、例題の場所を作る

LinuxまたはWindows上のWSLで、最後まで同じBashターミナルを使ってください。
Git、[uv](https://docs.astral.sh/uv/getting-started/installation/)、インターネット接続が必要です。
uvがXDG専用の環境を管理し、必要に応じてPython 3.12も取得します。
この例ではNode.jsやモデルのアカウントは不要です。

以下を実行します。導入によって`xdg`と`xdg-mcp`が追加され、`PATH`の設定でこのターミナルから使えるようになります。
`xdg_demo_dir`には、新しい例題用ディレクトリのパスを保存します。

```sh
uv tool install --python 3.12 git+https://github.com/Xpotato1024/xpotato-dev-governance.git@v0.4.6
export PATH="$(uv tool dir --bin):$PATH"
xdg --help

xdg_demo_dir="$(mktemp -d)"
mkdir "$xdg_demo_dir/csv-project"
cd "$xdg_demo_dir/csv-project"
printf 'Example directory: %s\n' "$xdg_demo_dir"
```

最後の行に、`csv-project`を作成した場所が表示されます。XDGはuvが別の場所で管理します。
現在の作業ディレクトリは`csv-project`です。以降もここで実行してください。
新しいターミナルでも使うには、一度`uv tool update-shell`を実行してシェルを開き直します。
導入に失敗した場合は、先へ進む前に末尾の対処表を確認してください。

<!-- xdg-example-begin -->

## 2. 出力機能と検証を作る

目標は、データをCSVとして出力して読み直しても、項目の内容が変わらないことです。
以下のデータには、日本語、項目内のカンマ、項目内の改行を含めています。
検証では、読み直したデータを元のデータと比較します。

例題のプロジェクトに、2つのファイルを作成します。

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
if actual != rows:
    raise AssertionError(f"CSV fields changed: {actual!r}")
print("CSV round trip: pass")
PY
```

この出力機能は、項目を引用符で囲まず、単純にカンマで結合する実装です。
検証にはPythonのCSV読み込み機能を使うため、項目が変わったことを検出できます。
この不具合は、体験のために意図して含めています。

## 3. 目標と検証コマンドを登録する

`init`は、プロジェクトの初期設定を`governance/`に作成します。
既存の設定を上書きすることはありません。
目標と受入条件は説明文で、`--check-argv`にはXDGが実際に実行するコマンドを指定します。

```sh
xdg --root . init \
  --project-id csv-example \
  --goal 'Export records without changing their fields' \
  --criterion 'Japanese text, commas and line breaks survive a CSV round trip' \
  --check-argv '["{python}", "check_csv.py"]'

git add exporter.py check_csv.py .gitignore governance
git -c user.name="XDG Example" -c user.email="xdg-example@example.invalid" \
  commit -qm "Define CSV acceptance check"

xdg --root . validate
xdg --root . plan --stage local
```

ここでの目標は「項目を変えずにデータを出力すること」、受入条件は「日本語・カンマ・改行が、CSVの出力と読み直しで維持されること」です。
コミットで開始時点の状態を記録します。氏名とメールアドレスの指定は、この例題のコミットだけに適用され、Gitの設定は変更しません。

`validate`は`"status":"pass"`を返すはずです。これは設定が正しいという意味です。
`plan`では、実行予定の検証として`["{python}", "check_csv.py"]`を確認できます。

通常の出力は、自動処理向けの1行のJSONです。ターミナルで読むときは、`xdg plan --stage local --pretty`のように`--pretty`を付けて整形できます。結果、終了コード、保存する証拠は変わりません。各オプションの説明は`xdg COMMAND --help`で確認できます。
実行時には、`{python}`がXDG自身のPython環境の実行ファイルに置き換わります。
この例はPythonの標準ライブラリだけを使います。追加のパッケージが必要な検証では、
対象プロジェクトのPython環境や、そのプロジェクトの実行用コマンドを指定してください。
この2つのコマンドは、まだ出力機能自体を検証していません。

## 4. 検証を実行し、失敗を確認する

`verify`は登録したコマンドを実行し、出力を保存します。
以下では、完全なJSONの結果をGitの管理対象外のディレクトリに残し、この体験に必要な項目だけを表示します。

```sh
mkdir -p .evidence
xdg_first_exit=0
xdg --root . verify --stage local > .evidence/first-run.json || xdg_first_exit=$?
printf 'Exit code: %s\n' "$xdg_first_exit"
[ "$xdg_first_exit" -eq 1 ]

"$(uv python find 3.12)" - <<'PY'
import json
from pathlib import Path
report = json.loads(Path(".evidence/first-run.json").read_text())
check = report["checks"][0]
if report["status"] != "failed" or check["exit_code"] != 1:
    raise SystemExit("Expected the broken exporter to fail")
print("Overall:", report["status"])
print("Check:", check["status"])
print("Failure log:", Path(report["output_dir"]) / check["logs"]["stderr"]["path"])
PY
```

期待する表示は次のとおりです。

```text
Exit code: 1
Overall: failed
Check: failed
```

最後に表示されるパスは、検証のエラーログです。
`CSV fields changed`というメッセージと、項目が崩れたデータが記録されています。
この段階では検証の失敗が正しい結果です。実装がまだ満たしていない条件について、XDGが証拠を残しました。

## 5. 出力機能を修正し、同じ検証を実行する

`exporter.py`だけを置き換えます。PythonのCSV書き込み機能を使うと、カンマや改行を含む項目を適切に引用符で囲めます。
同じ要件で修正を確かめるため、`check_csv.py`は変更しません。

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
"$(uv python find 3.12)" - <<'PY'
import json
from pathlib import Path
report = json.loads(Path(".evidence/fixed-run.json").read_text())
if report["status"] != "pass" or report["program_completion_authorized"] is not False:
    raise SystemExit("Expected a passing check without completion approval")
print("Overall:", report["status"])
print("Check:", report["checks"][0]["status"])
print("Completion authorized:", report["program_completion_authorized"])
print("Saved report:", report["report_path"])
PY
```

<!-- xdg-example-end -->

期待する表示は次のとおりです。

```text
Overall: pass
Check: pass
Completion authorized: False
```

保存したレポートには、検証対象のソース、コマンド、結果、ログの場所が記録されています。
`Completion authorized: False`は想定どおりです。ローカルの検証成功は証拠ですが、
この例では独立したレビュアーや、開発目標を閉じる権限を設定していません。

## 6. 作成したものを確認する

| `csv-project`内の場所 | 用途 |
| --- | --- |
| `exporter.py` | 修正した実装 |
| `check_csv.py` | 内容を変えていない動作検証 |
| `governance/` | 登録した目標・受入条件・検証設定 |
| `.evidence/first-run.json`と`.evidence/fixed-run.json` | 失敗した結果と成功した結果 |
| `.evidence/verification/` | 完全なレポートと、検証コマンドの出力ログ |

今回のケースが示すのは、指定したCSVの要件を満たしたことです。CSV全般への対応を証明するものではありません。
実際のプロジェクトでは、その要件に合った検証を用意し、確認範囲と結果をレビューしてください。

実行・受け入れ・完了の違いは、[基本的な考え方](concepts.md)で説明しています。
作業を自動で再開したい場合は、[ローカルでの作業管理](local-host.md)へ進んでください。
保存する作業状態、権限、信頼できるレビュー証拠を追加で設定します。
手動の検証を続ける場合は、[単独利用の手順](standalone-workflow.md)を参照してください。

## 手順どおりに進まないとき

| 表示・状況 | 確認すること |
| --- | --- |
| `uv: command not found`と表示される | [uvの導入手順](https://docs.astral.sh/uv/getting-started/installation/)に従って導入し、新しいターミナルで手順1から実行してください。 |
| `xdg: command not found`と表示される | 今のターミナルで`export PATH="$(uv tool dir --bin):$PATH"`を実行します。以後のターミナルでも使うには、`uv tool update-shell`を実行してシェルを開き直します。 |
| uvがソース、Python、依存パッケージを取得できない | GitHubとPythonパッケージの配布元への接続を確認します。組織のプロキシが必要な場合は、組織の設定と[uvの認証ガイド](https://docs.astral.sh/uv/concepts/authentication/)に従ってください。 |
| `init`が既存の統治設定があると表示する | そのディレクトリは初期化済みです。既存のファイルで続けるか、手順1から新しい一時ディレクトリを作ってください。 |
| Nodeやnpmの検証が実行される | XDG自身のソースを検証している可能性があります。`cd "$xdg_demo_dir/csv-project"`で例題へ移動し、`--root .`を使ってください。 |
| 終了コード2や設定不正のエラーになる | 例題で意図したCSVの失敗ではなく、準備の問題です。JSONのエラーを読み、前のコマンドが同じターミナルとディレクトリで完了したか確認してください。 |
| 検証中にソースが変わったと表示される | この例題の編集や他の書き込みを終えてから、安定したソースに対して再実行してください。 |

