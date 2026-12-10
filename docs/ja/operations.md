# 継続処理を定期実行し、未完了の作業を復旧する

[English](../operations.md) | [日本語](operations.md)

ローカルホストの主体、権限ポリシー、実行プロファイルを設定した後に使う説明です。ホストを繰り返し起動し、レビュー待ちの作業を失わずに復旧する方法を扱います。XDGをインストールしただけでは、バックグラウンドのサービスは起動しません。

目標をまだ作っていない場合は[はじめて使う](getting-started.md)を参照してください。状態と権限の詳細は[ローカルホスト](local-host.md)にあります。以下のコマンドは、それらが既に存在することを前提にした、導入先に合わせて変更するテンプレートです。

データベース、外部ポリシー、実行プロファイル、証拠権限者の設定が運用状態です。候補チェックアウトの外に保存し、バックアップしてください。ロードマップや定期的な読み取り専用レポートで不足を示すことはできますが、作業を行うには、設定済みの実行プロセスが必要です。

## 上限付きコントローラーの初期化と実行

プロジェクトを初期化し、Gitコミットを作成した後、[ポリシーと契約](policy-contracts.md)に従ってホストが所有する権限者とポリシーを作成します。実行権限付与には、実行主体、アクション、対象、パス、レコード、リスクプロファイル、明示的なステージを指定する必要があります。モデルのフェーズには[適格モデルのホスト設定](qualified-host.md)を、決定的なコマンドプロファイルには[ローカルホスト](local-host.md)を参照してください。

実行可能な導入後シナリオ `scripts/installed_journey.py` は、実際の署名付き受け入れを伴う、権限者・ポリシー・ワーカー・レビュアーの完全な設定例です。

```sh
xdg --root /srv/project host init \
  --database /srv/xdg-control/state.sqlite3 --implementer worker-a

xdg --root /srv/project host watch \
  --database /srv/xdg-control/state.sqlite3 \
  --trust-dir /srv/xdg-control/trust --policy /srv/xdg-control/policy.json \
  --profiles /srv/xdg-control/profiles.json \
  --max-steps 20 --max-seconds 45

xdg --root /srv/project host status \
  --database /srv/xdg-control/state.sqlite3 --trust-dir /srv/xdg-control/trust \
  --policy /srv/xdg-control/policy.json
xdg --root /srv/project host health \
  --database /srv/xdg-control/state.sqlite3 --trust-dir /srv/xdg-control/trust \
  --policy /srv/xdg-control/policy.json
```

`watch` は `run` と同様に、永続化したループを上限付きで1回呼び出すものです。サービスマネージャーが再起動します。`paused_budget`、`waiting`、`blocked` は、未完了作業を持つ可視の状態であり、受け入れを意味しません。外部ポリシーがない実行は拒否します。statusやhealthを読んでも、成功したスキャンのハートビートは更新しません。認可された延期を含む対象を調べるときは、同じ外部ポリシーを渡してください。検証設定が不足している場合は、保存済みレシートを捨てずにエラーにします。

適格性を確認したモデルを実行する場合は、`--profiles` を `--routing` に置き換え、`--policy` と `--trust-dir` は保持します。適格性は、正確なモデル、ハーネス、ロール、タスクファミリーと一致する必要があります。新たに追加したモデルや期限切れの適格性では、作業は未完了のままとなります。テキストAPIの成果物には別のレビュアーが必要です。ワーカーの入力にレビュアーの鍵を入れてはいけません。

## サービスマネージャーの例

次のsystemdユニットは導入用のテンプレートです。絶対パスと`User=xdg`を、導入先の境界に適した既存の専用サービスアカウントに合わせて置き換えてください。そのアカウントには、必要なプロジェクトと制御状態へのアクセス権だけを与えます。このテンプレートは、アカウントの作成やファイル権限の設定を行いません。信頼していない候補コードを、権限者の鍵にアクセスできる状態で実行してはいけません。本番ホストでは、ローカルのレシートコールバックを別の検証サービスに置き換えることもできます。

`ExecStart`には、そのサービスアカウントでXDGを導入した後、`command -v xdg`で確認した実行ファイルの絶対パスを指定します。
uvのツールとして導入した実行ファイルは、プロジェクトのチェックアウト外に置かれます。

`xdg-controller.service`：

```ini
[Unit]
Description=XDG bounded development continuation
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
User=xdg
WorkingDirectory=/srv/project
ExecStart=/absolute/path/to/xdg --root /srv/project host watch --database /srv/xdg-control/state.sqlite3 --trust-dir /srv/xdg-control/trust --policy /srv/xdg-control/policy.json --profiles /srv/xdg-control/profiles.json --max-steps 20 --max-seconds 45
TimeoutStartSec=60
KillMode=control-group
```

`xdg-controller.timer`：

```ini
[Unit]
Description=Resume XDG continuation after bounded runs

[Timer]
OnBootSec=30s
OnUnitInactiveSec=30s
Unit=xdg-controller.service

[Install]
WantedBy=timers.target
```

2つ目のサービスは、別のタイマーから毎分 `xdg ... host health` を実行します。古いスキャンまたは期限切れリースがあると非ゼロを返すため、ホストで既に使っているアラートの仕組みに接続してください。ホスト全体の停止を検出するには、別の監視マシンが必要です。コントローラープロセス内の関数は、自身の停止を検出できません。参照実装のhealth出力は、その限界を明示します。このリポジトリも `xdg init` も、タイマーを黙って導入したり、マシンの起動サービスを変更したりはしません。

GitHubの定期実行ワークフロー `Product continuity` は、可視化レポートを作成し、リリースチェックを実行します。プロバイダーの認証情報やリリース署名鍵を持たず、永続的な運用コントローラーとして扱うものではありません。

## 復旧、アップグレード、証拠

呼び出しの間で同じデータベースを保持します。期限切れリースは上限付きの復旧を起動します。結果が不確かな非冪等実行は、重複実行せずに調査へ回します。レビューレシートが不足していれば将来の期限を設け、その後に調査します。新しい指摘があると、完了済みの対象を直ちに再開します。ページ分割された永続イベント履歴は `host events --after N` で、タスクとログは記録された実行ディレクトリで確認できます。

対象が `completed` を返した後も、定期起動を維持してください。`next_wakeup_at` には、認証済みの義務・監査・指摘・完了レシートの有効期限と、それより早いリース、レビュー、認可された延期の期限が含まれます。その時刻にコントローラーを再び起動すると、期限切れの受け入れに対応する作業が再開します。既知の期限より前にもソース変更や権限失効は起こり得るため、定期スキャンも継続します。無効化された証拠の期限は、次回起動の計算に使いません。

認可されたソースまたは統治の変更後は、新しいレジストリスナップショットを取得し、ホストが選択するポリシーを更新して、`host rebase --revision NEW_GIT_SHA` を呼び出します。履歴と指摘を保持しつつ、古い受け入れと実行中クレームを無効化します。新しいソースに合わせるためにレシートを書き換えてはいけません。レビュアーが新しい候補を再評価する必要があります。

アップグレード前には、実行中のコントローラー呼び出しを停止し、SQLiteのバックアップAPIでバックアップを取得し、現在のパッケージとポリシーを保持します。ホストはスキーマバージョン1と、互換性を維持した認可列の追加に対応します。未知の新しいスキーマは拒否します。将来の移行に失敗した場合は、対応するデータベースとパッケージのバックアップを復元してください。書き込み中にWALモードのデータベース本体だけをコピーしても、整合性のあるバックアップにはなりません。
