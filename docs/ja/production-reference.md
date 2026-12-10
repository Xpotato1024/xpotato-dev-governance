# 生産管理ホストとデータのリファレンス

[English](../production-reference.md) | [日本語](production-reference.md)

XDGへ実行器を接続する運用者向けの資料です。先に[計画の実例](production-scheduling.md)を試してください。
公開Pythonモジュールは、[スキーマ](../../devgov/production_schema.py)、[計画器](../../devgov/scheduling.py)、
[独立検証器](../../devgov/schedule_verify.py)、[台帳](../../devgov/production.py)、
[ホストアダプター](../../devgov/production_host.py)、[予測](../../devgov/forecast.py)です。
設定ファイルは候補側の指示ではなく、信頼するホストの入力として扱います。

## ローカル実行設定

`ProductionExecutor(registry, database, config_path, policy_path, trust_dir)`は、
既存の`PolicyEngine`と`EvidenceAuthority`を使います。四つのホスト側パスは、すべての候補チェックアウトの外に置きます。
台帳はSQLiteのトランザクションと複数のローカル接続に対応します。分散データベースではなく、
WALデータベースをネットワークストレージに置くことを推奨するものでもありません。

| 設定項目 | 意味 |
| --- | --- |
| `schema_version` | 整数の`1`。 |
| `targets` | 対象IDから`{root, workspace_resource}`への対応。rootはXDGを初期化した実際のGit worktree。 |
| `actor_resources` | 主体IDから一つの有限共有資源IDへの対応。プロファイルはその資源を必ず予約。 |
| `profiles` | 正確なプロファイルIDと以下の設定。予約後に計画器が主体を差し替えることは不可。 |

| プロファイル項目 | 意味 |
| --- | --- |
| `kind`, `actor` | `machine`または`model`と、設定済みの主体。予約した実行方式と一致が必要。 |
| `minimum_demands` | 実際に使用する各資源の最小量。主体の枠、共有アカウント、GPUなどを含む。 |
| `writes` | ソース変更を認めるか。予約と一致させ、書き込みでは実際の作業場所も予約。 |
| `paths`, `record_ids` | 権限評価に使う空でないパス範囲と正規のガバナンスレコード。 |
| `timeout_s` | 正の実行上限、最大86,400秒。外側の実行予算で短くなる場合がある。 |
| `argv` | 機械コマンドの引数配列。`{python}`と`{task_file}`をシェルを介さず置換。 |
| `observed_events` | 信頼する機械コマンドの正常終了から、同じソースの`artifact_ready`や`check_pass`を記録可能。独立受け入れは不可。 |
| `qualification_resource` | モデルの同時実行上限を守る専用の再利用可能資源。省略時は主体の資源を使用。 |
| `external_effects` | `true`なら、汎用コマンドのローカル終了後も不明な占有を保持。外部の停止を確認するには信頼する独自の観測が必要。 |
| `routing_path` | モデル用の外部設定。`QualifiedProfileResolver`が確認した評価・プロファイル・主体は予約との一致が必要。 |
| `stage`, `risk_profile` | ポリシーの段階とリスク分類。既定は`local`と`standard`。 |
| `gate_receipts`, `approvals`, `unresolved_conditions` | 既存ポリシーの入力。保護された変更と必須ゲートは引き続き検査。 |

実行のたびに、実際のソースとリビジョン、レジストリ、現行の主体と権限を確認します。
モデルには正確なプロファイルの評価と有効な利用可能性の観測も必要です。
主体・モデル・アカウント・資源を変える代替実行は、新しい計画とclaimを必要とします。
通常のコマンド時間切れは、外部プロバイダーの停止を証明しません。実行器は不明な外部結果を保持する必要があります。
ローカルのプロセスグループ参照も診断情報であり、すべての外部作用が終了した証拠ではありません。

書き込み成功は`finish`の`source_after`と認証済み`artifact_ready`で記録します。
信頼するアダプターが変更前後のソースを観測し、台帳が関連対象を新しいソースへ結び直して旧検証と受け入れを再開します。
過去の実装成果物は、元のソースと証拠を保った明示的な観測済み遷移の列で引き継ぎます。
これは工程の因果関係を示す準備完了の記録で、最終ソースの正しさではありません。検査・受け入れ証拠には適用しません。
非書き込み処理は新しいソースを採用できません。隔離したworktreeには明示的な統合工程と、統合後の再検証が必要です。
内蔵アダプターは対象ごとに一つのrootと作業場所を対応させます。並列のworktreeには別々の対象と統合対象を指定するか、独自のソースアダプターを用意します。worktreeは自動作成しません。
後続の書き込みより前に行った全ソースのレビューを、最終的な受け入れには使えません。

## 永続API

`ProductionStore(path)`はコンテキストマネージャーで開きます。公開メソッドはJSONのオブジェクトまたは配列を返します。
変更処理はトランザクション内で行います。コールバックは信頼するホストが用意し、ワーカーに供給させません。
**claim**は予約資源を使って一つの試行を始める権利の記録、**fence**は古い担当からの更新を拒否する世代番号、
**outbox**は外部送信より先に保存する送信待ち記録です。

| メソッド | 契約 |
| --- | --- |
| `import_problem(problem, expected_version=...)` | 許可済みの範囲全体を登録・更新。工程を消失させず、ソースやポリシーの変更で証拠を無効化。 |
| `snapshot(program_id)`, `version(program_id)` | 全工程と生きている資源保持、比較更新に必要な版。UIの表示件数で台帳を削らない。 |
| `commit_plan(program_id, plan, expected_version=...)` | 正確な入力を独立検証し、予約を一体で確定。計画内容と元の入力を保存。 |
| `planning_basis(program_id)` | 予測に使う保存済みの正確な入力と計画を取得。後のsnapshotは別の入力。 |
| `claim(..., now, lease_s, request_id, authorize)` | 型付き依存、実資源、WIP、独立性、外部権限を確認し、送信前に試行・fence・outboxを永続化。 |
| `mark_dispatched`, `acknowledge`, `heartbeat` | 送信ID、実行器参照、リースを保持。新しい送信には現行のソース・ポリシー適合が必要。 |
| `finish(..., outcome, events, verify_evidence)` | 実績を追記し、宣言したイベントを認証。`execution_stopped: false`では不明な占有を保持。 |
| `recover_execution(..., observation, authorize=...)` | 再接続、信頼する証拠で終了、または隔離。再送には現在の権限も必要。 |
| `release_reservations(..., reason, authorize)` | 未開始の固定予約に対する明示的な復旧。実行中の保持は解放せず、選んだ予約を一体で更新。 |
| `retry_operation(..., authorize, reason)` | 停止を確認した後、理由と権限を持つ再試行を作る。失敗履歴は保持。 |
| `accept_order(..., evidence, verify_evidence)` | 全イベントと独立した全基準の被覆、実装者とは別の`release_authority`の証明を要求。WIPを解放するが製品全体は完了しない。 |
| `record_forecast`, `record_commitment` | 不変の履歴を追記。確約には現行の計画世代、根拠のある判定、結び付いた認可者が必要。 |
| `scan`, `status`, `health`, `events`, `attempts`, `outbox`, `metrics` | 全台帳を再照合し、未着手、実行結果の不明、走査の稼働を観測。 |

`authorize(operation, mode, bindings)`は明示的な許可判定を返します。
`verify_evidence(event, evidence, bindings)`は実際の認証に基づく`{valid, actor, roles, expires_at}`を返します。期限がある証明では、検証した`expires_at`を整数epoch秒で返し、期限切れで関連作業を再開します。
イベント証拠には`source_sha256`、`evidence_ref`、整数の`observed_at`を含めます。
独立受け入れは予約した独立主体、オーダー受け入れは対象の実装者に含まれない提供権限者を必要とします。
関与者が分からないことを、独立している証拠として扱いません。

実行結果は`succeeded`、`failed`、`timed_out`、`rejected`、`cancelled`です。
実行停止を信頼できる観測として示す`execution_stopped`が常に必要で、状態名だけでは資源を解放しません。
ローカルアダプターのタスクファイルには、工程・実行方式・claim・認可要求を渡しますが、署名鍵は渡しません。
標準出力は署名付き`receipt`を含められます。通常の文章はログです。

レビューの証明は既存の`obligation`種別を使い、工程ID、`production_event: independent_acceptance`、
範囲の版、正確なソース、リビジョン、対象、ポリシーを結び付けます。
提供工程は`completion`と`release_authority`、オーダーの証明は`completion`、オーダーID、
`production_event: order_acceptance`を使います。この生産管理上の証明で、開発目標の独立した完了承認を置き換えません。

## 予測データと確約の根拠

`forecast_completion(problem, data, simulations=200, seed=0, method="sgs")`は、データ全体と出所を保持します。
計画に使った正確なproblemを保存してください。予約後は`production basis`から元の入力を取り出します。
後のsnapshotから作った予測を、古い計画と組み合わせてはいけません。

| データ群 | 必要な内容 |
| --- | --- |
| `observations` | ID、見積キー、作業種類、正確なプロファイル、範囲分類、時間、成否、観測時刻、証拠参照。失敗後の復旧時間が分かる場合は`recovery_s`。 |
| `scenarios` | 見積キー、正の時間標本、証拠参照。校正済みの観測ではなく仮定として扱う。 |
| `shared_risks` | リスクID、確率、対象工程、共通遅延。停止シナリオは資源と使用不可区間も指定。 |
| `residuals` | 工程、経過時間、ソース、観測時刻、根拠のある残り時間標本。 |
| `calibration_records` | 学習に使っていない別々の予測・実績ID、発行・観測時刻、モデル・データ・ポリシー・対象群、前後のソースと範囲、学習IDと締切、分位点と実績証拠。未完了の対象も保持。 |

納期確約には、オーダーの`acceptance_operation_id`が必要です。
これは、すべての必須基準を覆い、独立受け入れを生み、残る全工程の後にある提供工程を指します。
指定がなければ、登録済みグラフの時間を予測することはできても、納品の約束を支持できません。
人間のレビュー待ちや提供承認に時間が必要なら、有限容量の工程として計画します。
明示した最後の工程は、署名付き提供イベントと全必須の現行証拠を確認したうえで、終了とオーダー受け入れを一体で確定します。

校正には20件以上の適格な別々の実績と、片側95%の保守的な二項分布の下限を使います。
20件あれば90%の約束が可能という意味ではありません。対応する証拠、十分な実測被覆率、
根拠のある予測分布、現行計画のすべてが必要です。統計的解釈は代表性のある独立した観測を仮定し、
データの出所と実環境の校正は運用側が用意します。

確約は不変ID、オーダー、計画、予測、範囲・リビジョン・ソース、ポリシー、納期、確率閾値、
リスク規則、認可者を保持します。変更は`supersedes`で前の確約を明示します。
容量・範囲・状態・時刻が変われば計画世代は古くなるため、現在の予測を作り直してから新しい約束を採用します。
最新の認可済み確約を計画に反映しつつ、最初の基準も履歴に残します。

## 常駐と監視の境界

`production run`は上限付きで作業を投入し、上限のあるローカルワーカーを待ちます。
`waiting`と`paused_budget`は運用状態で、完了ではありません。OSサービスや外側の制御器から繰り返し呼びます。
`scan`だけでは実行しません。`health`は正常走査の時刻を書き換えないので、独立監視側が走査停止を検出できます。
通知先はこのプロセスの外側で設定してください。

試行、実際の資源消費、当初の納期を保持します。スループットは受け入れたオーダーで数え、
依頼から受け入れまでと、投入から受け入れまでを分け、手直しや失敗試行も別に示します。
タスクを分割して納品数を増やすことはできません。周辺の責任分担は[運用](operations.md)を参照してください。
