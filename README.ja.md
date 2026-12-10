# Xpotato Development Governance（XDG）

[English](README.md) | [日本語](README.ja.md)

XDGは、AI開発ツールを使う開発者向けのPythonツールキットです。
プロジェクトの要件を記録し、登録した検証コマンドを実行して、結果を検証対象のソースと対応付けて保存します。
追加の作業管理機能を使うと、未完了の作業を保持し、実行をまたいで作業と独立したレビューを管理できます。

## 主な機能

- 目標、受け入れ基準、プロジェクトのルールを`governance/`に記録。
- 検証計画を実行し、JSON形式の結果、コマンドのログ、検証対象のソースを識別する情報を保存。
- CLIまたはMCPから、ファイルや作業に関連する要件とルールを取得。
- 追加の作業管理機能で、未完了作業の保存、許可したコマンドの実行、上限付きの再試行を管理。

## インストール

LinuxまたはWindows上のWSLで、Bash、Git、
[uv](https://docs.astral.sh/uv/getting-started/installation/)を使用します。
uvがXDGのPython環境を管理し、必要に応じてPython 3.12も取得します。導入にはインターネット接続が必要です。
以下の例では、モデルのアカウントやNode.jsは不要です。

このリポジトリのソースからインストールします。

```sh
uv tool install --python 3.12 git+https://github.com/Xpotato1024/xpotato-dev-governance.git
export PATH="$(uv tool dir --bin):$PATH"
xdg --help
```

これで、このターミナルではディレクトリを移動した後も`xdg`と`xdg-mcp`を使えます。
新しいターミナルでも使えるようにするには、`uv tool update-shell`を実行してください。
導入時のトラブルは、[はじめてのプロジェクト](docs/ja/getting-started.md)で説明しています。

## 最小の利用例

同じBashターミナルで次のコマンドを実行します。
一時ディレクトリにGitプロジェクトを作り、加算関数と、`add(2, 3)`が`5`を返すことを確かめる検証を用意します。

```sh
xdg_example_dir="$(mktemp -d)"
cd "$xdg_example_dir"
git init -q

cat > calculator.py <<'PY'
def add(a, b):
    return a + b
PY

cat > check_add.py <<'PY'
from calculator import add
assert add(2, 3) == 5
PY

xdg --root . init \
  --project-id addition-example \
  --goal 'Add two numbers' \
  --criterion 'add(2, 3) returns 5' \
  --check-argv '["{python}", "check_add.py"]'

git add calculator.py check_add.py .gitignore governance
git -c user.name="XDG Example" -c user.email="xdg-example@example.invalid" \
  commit -qm "Register addition check"

xdg --root . validate
xdg --root . plan --stage local
xdg --root . verify --stage local
```

`init`は`governance/`を作成し、コミットは例の初期状態を記録します。
`init`の出力にある外部ホスト（external host）は、後述する追加の作業管理機能の案内です。
この例の検証にはホストの設定は不要です。
`validate`は設定を確認し、`plan`は実行予定のコマンドを表示します。
`verify`は`{python}`をXDG自身のPythonに置き換えて`check_add.py`を実行し、`"status":"pass"`と
`"program_completion_authorized":false`を含むJSON形式の結果を返します。
結果とコマンドのログは、例のプロジェクト内の`.evidence/verification/`に保存されます。

この例で検証するのは`add(2, 3)`だけです。実際のプロジェクトでは、要件を確かめられる検証を選び、
製品の完了判断には独立した受け入れも行います。
検証の失敗、実装の修正、再実行による成功までの実習は、[はじめてのプロジェクト](docs/ja/getting-started.md)を参照してください。

既存のGitプロジェクトに導入する場合は、そのルートで、プロジェクトのID、目標、受け入れ基準、検証コマンドを
指定して`init`を実行し、生成された設定をコミットしてから`verify`を実行します。
`init`は、既存の`governance/`ディレクトリを上書きしません。

## 作業の自動実行

追加の作業管理機能を使うには、プロジェクトの作業ディレクトリ外に置くデータベース、権限のルール、
実行コマンドまたはモデルの設定、信頼できるレビューの証拠が必要です。
無人で継続するには定期実行も設定します。インストールだけでエージェントが起動することはありません。
設定は[ローカルでの作業管理](docs/ja/local-host.md)と[運用](docs/ja/operations.md)を参照してください。

コマンドは、作業管理機能を実行するOSユーザーの権限で動きます。
隔離が必要な場合は、別アカウント、コンテナ、外部の実行サービスなどを用意してください。
作業管理機能自体は隔離を提供しません。

## ドキュメント

| 目的 | ガイド |
| --- | --- |
| 初期設定済みのプロジェクトで検証を実行する | [単独利用の手順](docs/ja/standalone-workflow.md) |
| 目標、検証結果、受け入れの関係を理解する | [基本的な考え方](docs/ja/concepts.md)・[図で理解するXDG](docs/ja/visual-guide.md) |
| 実装済みの範囲と運用の証拠を確認する | [実装状況](docs/ja/implementation-status.md) |
| コーディング用コマンドやモデルAPIを接続する | [モデルの実行](docs/ja/model-execution.md) |
| AIクライアントや既存の開発ツールと接続する | [MCP](docs/ja/mcp.md)・[既存ツールへの組み込み](docs/ja/integration-boundary.md) |
| 別パッケージのNode評価関数を使う | [Nodeパッケージ](packages/xdg-core/README.ja.md) |

利用者、運用者、API利用者向けのガイド全体は、[ドキュメント一覧](docs/ja/README.md)を参照してください。

## 開発

開発環境の準備、不具合報告、必要な検証は[貢献ガイド](CONTRIBUTING.ja.md)を参照してください。
XDG自身の開発には、PythonとGitに加えてNode.js 24以上とnpmが必要です。

## ライセンス

XDGは[Apache License 2.0](LICENSE)で提供します。
帰属表示と取り込んだコードの出典は、[NOTICE](NOTICE)と
[PROVENANCE.json](packages/xdg-core/PROVENANCE.json)に記録しています。
