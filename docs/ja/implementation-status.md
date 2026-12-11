# XDG の導入状況を確認する

[English](../implementation-status.md) | [日本語](implementation-status.md)

XDG を組み込む担当者は、まず使いたい操作を一つ選び、次の四つを区別して確認します。
試すときは[はじめてのプロジェクト](getting-started.md)や使い捨てのデータベース（DB）を使ってください。各層の関係は[図解](visual-guide.md)で確認できます。

1. **実装済み**　導入版と `xdg --help`、`xdg production --help` などのグループ別ヘルプをこの版の一覧と照合します。MCP（Model Context Protocol）の `tools/list` には接続時に有効なツールだけが出ます。
2. **設定済み**　実際に使うルート、DB、主体、起動オプションを表の前提と照合します。必要な入力がなければ未設定です。
3. **実行の証拠あり**　現行ソースでの出力を保存するか、表に示した記録を照合します。サンプルの成功で分かるのは、その試行の結果までです。
4. **実際の操作で強制**　マージやリリースに使う経路を追い、安全な試験環境で古い証拠や証拠の欠落により更新が止まることを確認します。別経路も調べます。

## 導入時の機能・確認一覧

CLI ではコマンドの前に `xdg --root PATH` の形でプロジェクトを指定できます。表の入口を手掛かりに、具体的な引数はグループ別ヘルプで確認します。多くの操作は JSON を返すので、必要に応じて保存します。生産管理で `--output` を指定するとファイルにも書き込みます。

`xdg_` で始まる名前は MCP ツールです。MCP 固有の条件が付かない 7 件は既定で使えます。残りは[接続設定](mcp.md)で決まります。ホスト DB への接続時や MCP での生産台帳の指定時には照会目的でも SQLite の初期化が起こり得ます。プロジェクト外から**生産台帳を読み取り専用で照会**するには、CLI で `--program` と絶対パスの `--database` を指定し、`--root` と `--output` を省きます。登録後の台帳操作には同じプログラムと DB を使い、権限に関わる入力は作業ツリーの外に置きます。

<!-- inventory -->

### プロジェクト・検証・コンテキスト

| 入口 | 副作用 | 前提設定 | 動作・証拠の確認 | 信頼境界 | 手順 |
| --- | --- | --- | --- | --- | --- |
| `xdg --version` | 導入版を表示 | CLI をインストール | MCP の `serverInfo.version` と照合 | 版だけでは設定状況は分からない | [導入](getting-started.md) |
| `xdg init` | `governance/` を作成し `.gitignore` の不足項目を追記 | プロジェクト ID、目標、基準、検証コマンド | 生成ファイルを確認して検証 | コマンドの実行前に内容を確認 | [導入](getting-started.md) |
| `xdg validate` | 台帳を検査 | プロジェクトルート | `status`、記録数、`snapshot` を確認 | 記録済みの範囲の整合性に限る | [導入](getting-started.md) |
| `xdg context` `xdg_context` `xdg record` `xdg_record` `xdg impact` | 規則・影響範囲を照会 | コンテキストにはパスや ID、個別記録・影響には ID を指定 | 依存先、該当記録、影響する検証を確認 | 未記録の依存は検出できない | [文脈](context.md) |
| `xdg packet` `xdg chunk` `xdg benchmark-context` | 文脈を生成・計測し、内容を取得 | 順にタスクとトークン上限、参照先、計測ケース | マニフェスト、期待ハッシュ、トークン数を照合 | 版と権限の参照はホストが検証 | [文脈](context.md) |
| `xdg plan` `xdg_plan` | 検証計画を表示 | 定義済みの段階 | コマンドと制限時間を確認 | 検証は未実行 | [計画](standalone-workflow.md) |
| `xdg verify` `xdg_verify` | プロセスを実行しログを保存 | 信頼できる検証コマンドと段階（CLI は `--stage`）。MCP は `--allow-execution` が必要 | 既定の `.evidence/verification/` 配下で `result.json`、ソースのハッシュ、終了値、ログを確認 | サービスまたは呼出者の権限で動く。合格してもマージ権限は得られない | [検証](verification.md) |
| `xdg reconcile` `xdg_reconcile` | 残作業を算出 | 目標、版、任意の観測状態 | 不足と次の操作を確認 | 呼出者の観測は未認証 | [継続](continuity.md) |

### 契約・署名・権限

| 入口 | 副作用 | 前提設定 | 動作・証拠の確認 | 信頼境界 | 手順 |
| --- | --- | --- | --- | --- | --- |
| `xdg contracts validate` `xdg contracts generate` | 検査、または定義ファイルの生成。`--check` は比較のみ | 契約と任意の実例、生成には出力先 | 検査結果・生成物の差分を確認 | 要件の網羅性は別途レビュー | [契約・権限](policy-contracts.md) |
| `xdg authority init` | 鍵と信頼ストアを作成 | 外部の `--trust-dir`、プロジェクト ID、主体一覧 | プロジェクト、主体、役割を照合 | 作業者から鍵を隔離 | [契約・権限](policy-contracts.md) |
| `xdg authority sign` | 署名した記録を出力 | 信頼ストア、署名主体 `--actor`、署名対象 `--payload` | 出力を保存し、署名者と期限を検証 | 記録の内容は別途独立に審査 | [契約・権限](policy-contracts.md) |
| `xdg authority verify` | 署名と条件を検証 | 信頼ストア、`--envelope`、範囲照合には期待値 `--binding` | 主体・役割・現行ソース・期限を照合し、異なる期待値で拒否を確認 | 期待値は署名者と独立に用意 | [契約・権限](policy-contracts.md) |
| `xdg policy-conflicts` | 人間の方針（L0）を静的検査 | 外部ポリシー、主体の検査には信頼ストアも指定 | `diagnostic`、`principal_check`、衝突例を確認 | 静的検査で操作は認可されない | [方針](l0.md) |
| `xdg norm-catalog` `xdg norms` | 規範の候補を抽出・適用状況を照会 | 候補には対象段階、照会には外部ポリシー | 不足を確認し `--check-framework` で照合 | ホストが規範を採用し現行の証拠を検査 | [規範](norms.md) |
| `xdg policy-check` | 要求を評価 | 外部ポリシー、信頼ストア、要求、必要な証拠 | `allowed` と理由を確認 | 呼出側が実際の操作時に判定を適用 | [契約・権限](policy-contracts.md) |

### モデルの選択と実行

| 入口 | 副作用 | 前提設定 | 動作・証拠の確認 | 信頼境界 | 手順 |
| --- | --- | --- | --- | --- | --- |
| `xdg route` `xdg model-candidates` | 障害の振り分け・候補照会 | 検出層とシグナル、または役割と作業分類 | 担当層・候補一覧を確認 | 原因の検証と適格性の評価は別途必要 | [選択](model-routing.md) |
| `xdg models probe` | 実行ファイル検索・API 照会 | 実行構成、必要な接続資格情報 | `available`、理由、期限を確認 | 実行ファイルがあってもログイン状況は不明 | [構成](model-execution.md) |
| `xdg models select` | 選択を計算 | タスク、構成、評価、利用状況 | 選択した構成・拒否理由を確認 | 実行権限は付与されない | [構成](model-execution.md) |
| `xdg models run` `xdg models evaluate` | コマンド実行・API 呼出。課金の可能性あり | 実行構成と要求または評価セット | 応答・実測値と構成のハッシュを照合 | 送信内容と費用を管理。模擬接続で実サービスの適格性は示せない | [構成](model-execution.md) |

### MCP とホストの永続状態

| 入口 | 副作用 | 前提設定 | 動作・証拠の確認 | 信頼境界 | 手順 |
| --- | --- | --- | --- | --- | --- |
| `xdg mcp` `xdg-mcp` | 標準入出力サーバーを起動。DB 指定時はファイル初期化があり得る | 固定したプロジェクトルート、必要な外部 DB | `initialize`、`notifications/initialized`、`tools/list` を順に送信 | 利用者とツールの制限はクライアント・ホストが担当 | [接続](mcp.md) |
| `xdg host init` `xdg host rebase` | DB に目標を登録・更新 | 外部 DB、目標、版、初回は `--implementer` で実装者を列挙 | 版、スナップショット、再開した作業を照合 | 実装者を漏れなく申告し変更後に証拠を再検査 | [ホスト](local-host.md) |
| `xdg host sync` | キューと走査時刻を DB に保存 | 登録済み目標、利用中の信頼ストアとポリシー | イベントの `reconciled` と `last_scan` の更新を確認 | 再走査には外部の定期起動が必要 | [ホスト](local-host.md) |
| `xdg host status` `xdg_host_status` `xdg host health` `xdg_host_health` | 作業・稼働状況を照会 | 目標とホスト DB。MCP は `--database` で公開 | 状態は停止中の作業と `last_scan`、稼働状況は `last_successful_scan` と `expired_leases` を確認 | 状態照会では書き込みロックを取得し、最後にロールバックする。どちらも稼働時刻を更新しない | [ホスト](local-host.md) |
| `xdg host observations` `xdg host events` | 観測・履歴を照会 | 目標とホスト DB | 保存済みの観測とイベントの順序を照合 | 履歴だけでは現在の有効性は分からない | [ホスト](local-host.md) |
| `xdg host claim` `xdg host heartbeat` `xdg host finish` | DB で作業を確保・延長・終了 | 主体、以降は現行の確保記録、終了には結果 | 確保記録、期限、イベントを照合 | 古い確保記録で終了できない。作業成功だけでは受け入れ不可 | [ホスト](local-host.md) |
| `xdg host finding` | 指摘を DB に保存 | 目標、主体、指摘データ | 同期後のイベントと残作業を確認 | 必須の指摘は処置まで追跡 | [ホスト](local-host.md) |
| `xdg host ingest` `xdg_ingest` | 署名を検証し DB に取り込む | 目標、署名済み記録、`--trust-dir` と適用ポリシー。MCP は `--database` と `--allow-execution` で表示 | `receipt_ingested` と再評価後の状態を確認 | 表示だけでは検証器は使えない。役割・独立性・期限を確認 | [接続](mcp.md) |
| `xdg host run` `xdg host watch` | 上限付きで作業を実行し DB を更新 | 目標、信頼できる `--profiles` または `--routing`、構成に応じた権限 | `executed_steps`、イベント、目標の状態を確認 | 隔離・定期起動・独立監視は運用側で用意 | [ホスト](local-host.md) |

### 生産計画・実行・受け入れ

| 入口 | 副作用 | 前提設定 | 動作・証拠の確認 | 信頼境界 | 手順 |
| --- | --- | --- | --- | --- | --- |
| `xdg production plan` `xdg_production_plan` `xdg production verify-plan` `xdg_production_verify` | 計画を作成・独立検証 | 資源を含む問題、検証には計画も必要 | 割当と `valid` を確認し、資源の重複も試す | 資源の予約・作業の実行は未実施 | [生産管理](production-scheduling.md) |
| `xdg production forecast` `xdg_production_forecast` `xdg production assess` | 納期を予測・評価 | 問題に加えて予測には所要時間データ、評価には計画・予測・注文・期日・確率の下限 | 校正状況と `supported` を確認 | 条件付き推定。最後の受け入れ工程も計画に含める | [生産管理](production-scheduling.md) |
| `xdg production import` | 台帳を作成・更新 | 外部の全工程データと DB。更新には現行版を使用 | スナップショットの範囲と状態照会の版を照合 | 対象範囲と入力はホストが管理 | [生産管理](production-scheduling.md) |
| `xdg production commit-plan` | 資源を一括予約 | 同じスナップショットから作った計画、`--expected-version` | `plan_id` と状態照会の予約を照合 | 実行時に再認可が必要 | [生産管理](production-scheduling.md) |
| `xdg production run` | 再計画・プロセス起動・試行記録 | 資源、`--config`、`--policy`、`--trust-dir` | 試行をイベント・実出力と照合し、並列性は実行時間の重なりで確認 | 適格な実行環境が必要。実行終了後も残作業を確認 | [生産管理](production-scheduling.md) |
| `xdg production status` `xdg_production_status` `xdg production health` `xdg_production_health` | 残作業・稼働状況を照会 | 既存台帳とプログラム。MCP は `--production-database` が必要 | `reservations`、`last_scan`、`healthy`、結果不明の試行を確認 | 独立監視から照会。読み取りで走査時刻は進まない | [台帳](production-reference.md) |
| `xdg production snapshot` `xdg production plans` `xdg production basis` | 現行工程・計画履歴・計画時の入力を照会 | 登録済みプログラム、基準の取得には予約済み計画 | 保存された入力・計画と対象版を照合 | 現在の状態と予測の基準は異なり得る | [台帳](production-reference.md) |
| `xdg production events` `xdg production attempts` `xdg production outbox` | 実行・送信履歴を照会 | 登録済みプログラム | 再起動の前後で試行と送信待ち記録をイベントに照合 | 送信結果が不明なら再試行前に実行側で確認 | [台帳](production-reference.md) |
| `xdg production metrics` `xdg production forecasts` `xdg production commitments` | 実績・予測・納期確約を照会 | 登録済みプログラム | 集計期間と保存記録を照合 | 実際の納品は別途確認 | [台帳](production-reference.md) |
| `xdg production scan` | 台帳を照合し走査時刻を更新 | プログラムと定期起動 | `last_scan` と遅延作業を確認 | 定期起動の停止が監視で検出されるか試す | [台帳](production-reference.md) |
| `xdg production recover` | 試行を復旧または隔離 | `--attempt`、現行の `--fence`、外部の観測記録 | 再開前に `action`、資源の占有、試行履歴を確認 | 実行結果の確定には信頼できる観測が必要 | [台帳](production-reference.md) |
| `xdg production record-forecast` `xdg production commitment` | 予測または認可済みの納期確約を記録 | 予測の記録には予測データ、確約には注文・証拠・ポリシー・信頼ストア | 保存 ID・ハッシュと計画・判定を照合 | 納期確約には権限者の判断が必要 | [台帳](production-reference.md) |
| `xdg production accept-order` | 注文を受け入れ仕掛枠を解放 | 注文、ポリシー、信頼ストア、`--input` に現行の独立レビュー証拠と別途 `release_authority` の署名記録 | `accepted`、注文 ID、受け入れ時刻を台帳と照合 | 注文の受け入れで製品完了やマージは認可されない | [台帳](production-reference.md) |

<!-- /inventory -->

## マージ経路で確かめること

信頼できるホストから[公開コントローラー](l0.md)を呼び、ベース、変更先端、検証したマージコミット、全変更パス、現在の CI、権限、独立した署名記録を再照合します。
実際の更新を検証済みの候補に限定し、更新後は親コミットとツリーを照合します。迂回経路はリポジトリの保護設定で塞ぎます。
`xdg verify` の合格は検証の証拠に限られます。[定期ワークフロー](../../.github/workflows/reconcile.yml)が行うのは構造の照合と検証です。実作業の定期起動と独立監視は[導入側](integration-boundary.md)で用意します。

信頼する[規範一覧](norms.md)で必須とした規範が未分類の場合や、現行の証拠が欠ける場合は、操作判定で止められます。署名記録の対象ソース、規範、操作、範囲、実装者、言語を照合してください。ガイドには、開発に参加していない読者が最初の手順を実行し、結果を説明できた証拠も必要です。

## 運用の受け入れに必要な証拠

1. すべての必須要件について、現在のソースに結び付いた受け入れ証拠。公開手順の独立した実行と結果の解釈も含めます。
2. 必要な権限と職務分離を設定した実装・レビュー・リリースの主体、および本文を取得できる証拠成果物。
3. 実際の永続対象に対する定期起動と再起動の観測。独立した監視によるスケジューラー停止の検出と復旧確認も含めます。
4. モデルを使う運用では、実際のモデル・ハーネス・タスク種別ごとの実測適格性。
5. 必須指摘の処置記録と、現在の観測に対する独立した完了レシート。生産計画についても、資源と受け入れ工程の設定、および実際の導入先での証拠が必要です。

[運用](operations.md)では、運用者が起動するサービスを説明しています。
[継続開発と完了判定](continuity.md)では、新しい指摘や証拠の失効によって作業が再開する条件を説明しています。
保守担当者は、XDG自身の[受け入れ対応表](maintainers/development-acceptance.md)と
[過去の監査記録](maintainers/development-audit-2026-12-10.md)も確認できます。
