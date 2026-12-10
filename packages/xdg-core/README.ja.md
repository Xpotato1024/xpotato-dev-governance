# @xpotato/xdg-core

[English](README.md) | [日本語](README.ja.md)

開発の証拠と作業の割り当て候補を評価する、依存パッケージ不要の Node.js 24 向け
ESM パッケージです。Hub のチェックアウト、サービス、ネットワーク、認証情報、
データベース、スケジューラーを必要としません。契約、コンテキスト、ポリシー、
永続化ホストの機能は Python 版 XDG が提供し、この Node パッケージと役割を分けています。
[XDG の概要](../../README.ja.md)と[ドキュメント](../../docs/ja/README.md)も参照してください。

## 利用と検証

リポジトリのルートで検証を実行します。

```sh
npm --prefix packages/xdg-core test
npm --prefix packages/xdg-core run test:pack
```

ローカルで配布用のパッケージを作成します。

```sh
cd packages/xdg-core
npm pack
```

利用側では、生成した tarball を `npm install /path/to/package.tgz` でインストールできます。
リポジトリはオープンソースです。`package.json` の `"private": true` は、npm レジストリへの
誤公開を防ぐ設定です。npm でのリリースや API の安定性は、現時点では約束していません。

公開 API は次のとおりです。

- `classifyDelegatedExecutionEvidence(plan, receipts, now)`：コマンド、パッチ、
  ソースツリー、時刻、終了結果の証拠を評価します。レビュー可能という結果は、承認を意味しません。
- `evaluateReviewEvidence(snapshot, expected, ownerId)`：渡された CI、承認、依存関係の情報と、
  それらが対象リビジョンに対応しているかを評価します。マージを許可する機能はありません。
- `adviseAssignments(snapshot)`：渡されたスナップショットから、従来仕様と互換性のある
  割り当て候補を返します。計画、依存関係やレビュアーの競合、稼働状況、容量を検証します。
  容量の予約、モデルの適格性判定、作業の起動、権限の付与は行いません。

配布物の検証では、実際に作成した tarball を、オフラインの npm を使って独立した利用側環境へ
インストールし、公開 API を確認します。内部の shadow-permit トランザクション検証用コードは、
tarball に含めません。

## 責任範囲と出典

これらの評価器は、Hub の特定リビジョンから取り込んだコードを固定し、出典を追跡しているものです。
元のリビジョン、ファイルパス、blob 識別子、変更内容は
[PROVENANCE.json](PROVENANCE.json) に記録しています。従来の役割名、時間制約、容量制約は、
互換性のために保持している挙動であり、XDG 全体の共通ポリシーではありません。

shadow-permit アダプターは内部用で、元の実装との互換性を検証するために保持しています。
トランザクション、permit の発行と消費、本人確認、時計、信頼できる証拠の取得元、
スケジューリング、実際の操作はホストの責任です。評価するデータは呼び出し側から渡されます。
これらの関数自体は、主張の真正性を認証したり、独立したレビューの実施を保証したりしません。

## ライセンス

[Apache License 2.0](LICENSE) を適用します。XDG と取り込み元の著作権表示は
[NOTICE](NOTICE) を参照してください。Hub の元の[ライセンス](licenses/hub/LICENSE)と
[NOTICE](licenses/hub/NOTICE)も保持しています。取り込み後に変更したファイルには変更表示を付け、
対応関係を `PROVENANCE.json` に記録しています。

ライセンスの正文は英語です。この README はパッケージの説明であり、ライセンス条文を置き換えるものではありません。
