# Xpotato Development Governance（XDG）

[English](README.md) | [日本語](README.ja.md)

**モデルに依存せず、証拠に基づく完了判定と、再開可能な継続開発を支える開発統治フレームワークです。**

XDG 0.2は、再利用できる開発ルールと、必要に応じて利用する永続ローカルホストを提供します。
明示した要件、契約、作業範囲に応じたコンテキスト、モデルの適格性評価、検証、独立した受入判定をつなぎます。
成果物品質、継続的開発、開発統治、開発速度を同等に重視します。

ワーカーが正常終了しても、**開発目標の完了にはなりません**。
ホストは未実装機能、レビュー待ちの作業、発見された問題を再起動後も保持します。
完了には、すべての必須基準と監査に対する有効な認証済み証拠に加え、
実際に観測したソースに結び付いた独立したリリース判断が必要です。

## インストール

動作を検証している環境はLinuxと、WSLを利用するWindowsです。Python 3.10以上とGitが必要です。
通常のPython利用ではNodeは不要ですが、各プロジェクトが宣言する検証には追加の実行プログラムが必要な場合があります。
内容をレビューしたチェックアウトからインストールしてください。

```sh
git clone https://github.com/Xpotato1024/xpotato-dev-governance.git
cd xpotato-dev-governance
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/xdg --root . validate
```

Debian/Ubuntuで`ensurepip`が含まれていない場合は、`python3-venv`パッケージを導入するか、
導入済みの`uv`で`uv venv --seed .venv`を実行して環境を作成してください。

## 別のプロジェクトで使う

受入条件と、実際に実行する検証コマンドを指定して、対象プロジェクトを初期化します。
既存の`governance`ディレクトリを上書きすることはありません。

```sh
/path/to/xdg/.venv/bin/xdg --root /path/to/project init \
  --project-id my-project \
  --goal 'Preserve CSV records through import and export' \
  --criterion 'Headers, Japanese text and quoted commas round trip unchanged' \
  --check-argv '["python3", "check_csv.py"]'
```

`/path/to/xdg`をこのリポジトリの絶対パス、`/path/to/project`を対象プロジェクトのパスに置き換えてください。
この例では、CSVの入出力でヘッダー、日本語、引用符で囲まれたカンマを維持することを受入条件としています。
対象プロジェクトに`check_csv.py`を用意し、必要ならGitを初期化して、生成された統治用ファイルと検証コードをコミットします。
続いて、次を実行します。

```sh
/path/to/xdg/.venv/bin/xdg --root /path/to/project verify --stage pr
```

初期化処理は指定された範囲を登録します。検証に合格する実装や、受入証拠を自動的に用意するものではありません。
検証結果と継続処理については[単独利用の手順](docs/ja/standalone-workflow.md)、
外部ポリシーと証拠を認証する権限主体を使った永続実行については[ローカルホスト](docs/ja/local-host.md)を参照してください。

## 主な機能

| 分野 | 利用するコマンド・入口 | 詳細 |
| --- | --- | --- |
| 型付き契約、単位、導出制約、TypeScript・スキーマ生成 | `xdg contracts` | [契約とポリシー](docs/ja/policy-contracts.md) |
| 有効なレコードのグラフ、推移的依存関係、厳密なトークン数のパケット、ハッシュ指定取得 | `xdg context`, `packet`, `chunk`, `benchmark-context` | [コンテキスト](docs/ja/context.md) |
| 外部ポリシー、範囲を限定した権限付与、保護対象変更、署名付き証拠、条件付き例外 | `xdg authority`, `policy-check` | [契約とポリシー](docs/ja/policy-contracts.md) |
| 検証の実行、段階ごとの予算、ソース変更の検出、ログ保持 | `xdg plan`, `verify` | [検証](docs/ja/verification.md) |
| 永続的な作業獲得、リース、古い実行の排除、再試行、インシデント、独立した完了判定 | `xdg host` | [ローカルホスト](docs/ja/local-host.md) |
| 作業クラス、タスク固有の適格性評価、適格性を満たす代替モデル | `xdg models`, `host --routing` | [適格性評価を使うホスト](docs/ja/qualified-host.md) |
| CLI、認証済みの既存コマンドツール、ローカル・リモートの互換API | `xdg models run` | [モデル実行](docs/ja/model-execution.md) |
| プロジェクトのルートを固定したMCP標準入出力ツール | `xdg-mcp --root /path/to/project` | [MCP](docs/ja/mcp.md) |
| 定期的な継続処理と独立した健全性確認 | `host watch`, `host health` | [運用](docs/ja/operations.md) |
| 出典を固定して取り込んだ、独立したNodeの証拠判定関数 | `packages/xdg-core` | [Hubとの境界](docs/ja/integration-boundary.md) |

機械可読な製品機能一覧は[governance/development-target.json](governance/development-target.json)にあります。
証拠の要件はリポジトリで管理し、実際の受入判定は認証済みの実行時観測で確立します。
[開発受入一覧](docs/ja/development-acceptance.md)と[性能測定の手順](docs/ja/performance.md)も参照してください。

## 役割分担、開発速度、不完全さの許容範囲

役割と作業クラスは別々に扱います。Sol・Neon・Opusは上位ワーカーの候補です。
Terra・Sonnet・Hydrogen、適したローカル環境、DeepSeekは、適格性を確認した範囲の作業を担当できます。
Luna・Haikuは、意味判断を伴うものの指示と範囲を厳しく限定できる作業の候補です。
既知の決定的な作業はD0のツールで直接実行します。Carbonは、長い工程を要する難しい推論の候補でもあります。
これらは候補を探すための分類であり、プロジェクトで実測した適格性や権限の付与を意味しません。
[モデル割り当て](docs/ja/model-routing.md)に一次資料と評価範囲を記載しています。

ポリシーは、累積負債の予算内で、範囲と期限を限定した延期を認めます。
必須検証と独立した受入判定は免除できません。実行予算の上限に達した場合は、未完了の作業を永続化して実行を一時停止します。
未実装の作業を完了として扱うことはありません。
[開発速度](docs/ja/velocity.md)と[継続開発](docs/ja/continuity.md)を参照してください。

## XDG自身の開発と検証

XDG自身の検証計画には、PythonとGitに加えて**Node 24以上とnpm**が必要です。
`dev`追加依存には、インストール済みwheelを使う受入検証に必要なビルドバックエンドが含まれます。
このリポジトリで次を実行します。

```sh
.venv/bin/python -m pip install ".[dev]"
.venv/bin/xdg --root . plan --stage local
.venv/bin/xdg --root . verify --stage local
.venv/bin/xdg --root . verify --stage pr
```

短時間の`local`計画では、スキーマ、生成された型定義、Python・Nodeの動作を確認します。
`pr`と`release`計画では、さらに別の利用環境へのwheelインストール、実装・レビュー・再起動を含む一連の動作、
梱包済みNodeパッケージ、宣言済みの性能予算を検証します。
レポートとサイズを制限したログは`.evidence/`に保存し、コミット、ソース、ポリシーのダイジェストを含みます。
エージェントを使って変更する前に[エージェント向けガイド](AGENTS.ja.md)を確認してください。
変更の提案と検証の手順は[貢献ガイド](CONTRIBUTING.ja.md)に記載しています。
[ドキュメント一覧](docs/ja/README.md)から、すべてのガイドの日英版を開けます。

## 導入時の責任範囲

ローカルホストは、自身のOSユーザー権限で信頼済みのコマンドを実行します。
権限主体ごとの鍵と候補ソースのパスの分離は、ローカルの信頼境界を明示するものです。
**同じOSユーザーで動く悪意あるコードに対する隔離は提供しません。**
そのような脅威を想定する環境では、別アカウント、コンテナ、外部検証サービスなどによる隔離が必要です。
プロバイダーのアカウント、実測によるモデル評価、ホストが選択するポリシーは導入時の設定であり、認証情報は同梱しません。
テキストAPIの出力はレビュー対象の成果物です。変更の適用は、コーディングCLIまたは明示した別のハーネスが担当します。

HubはXDGに依存できます。XDGはHubのチェックアウト、サービス、認証情報、ランタイムを必要としません。
Hubの移行はこのリリースから独立しています。取り込んだNodeコードには、固定した出典、著作権等の表示、元のテストを保持しています。
ソースの公開は、PyPI・npmへの公開やHubへの導入を意味しません。

## ライセンス

XDGは[Apache License 2.0](LICENSE)で提供します。著作権等の表示は[NOTICE](NOTICE)を参照してください。
Hub由来のコードには、上流のライセンスと表示、ファイル単位の出典を保持しています。
詳細は[PROVENANCE.json](packages/xdg-core/PROVENANCE.json)と[licenses/hub](packages/xdg-core/licenses/hub)を参照してください。
ライセンスの条件は英語のLICENSE本文に定めています。
