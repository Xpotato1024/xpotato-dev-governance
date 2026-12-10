# 取り込んだコードの出典と互換性の制約

[English](../../maintainers/code-origins.md) | [日本語](code-origins.md)

取り込んだコード、出典表示、Nodeパッケージの入力契約を変更する保守担当者向けの資料です。通常のインストールや運用で、元のプロジェクトを理解する必要はありません。現在の入口については[組み込み方](../integration-boundary.md)を参照してください。

## 取り込んだもの

`@xpotato/xdg-core`の一部の評価関数は、[Xpotato Hub](https://github.com/Xpotato1024/xpotato-hub)から、コミット`380d6ed20829d59663241494a3b514b315d38ba9`に固定して取り込みました。一度だけコピーしたソースであり、XDGのビルドや実行でHubを取得したり、そのサービスやチェックアウトを必要としたりはしません。

| 現在の構成要素 | 元の場所 | 取り込み方 |
| --- | --- | --- |
| `src/delegated-execution-evidence.mjs` | `apps/local-hub/domain/delegated-execution-evidence.mjs` | そのまま固定してコピー。 |
| `src/assignment-advisor.mjs` | `apps/local-hub/domain/assignment-advisor.mjs` | そのまま固定してコピー。 |
| `src/review-evidence.mjs` | `packages/hub-review-permit/permit.mjs` | 純粋なスナップショットの検証を抽出し、操作を認可できない公開ラッパーを追加。 |
| `src/internal/shadow-permit.mjs` | `packages/hub-review-permit/permit.mjs` | 互換性を検証するため、トランザクション処理を内部に保持。公開パッケージのAPIではない。 |

元のテストのアサーションは維持し、インポート先と出典・変更表示を調整しています。公開APIの追加テストでは、証拠の評価だけで権限を与えられないことを確認します。模擬的なCI表示アダプター、運用の作業獲得処理、役割の登録簿、スケジューラー、ランナーは取り込んでいません。

ソース、テスト、ライセンスの全ファイルについて、元のblob SHAを含む正確な対応を[PROVENANCE.json](../../../packages/xdg-core/PROVENANCE.json)に記録しています。派生部分を変更・配布する場合も、この記録、取り込んだ[Apache-2.0ライセンス](../../../packages/xdg-core/licenses/hub/LICENSE)、元の[NOTICE](../../../packages/xdg-core/licenses/hub/NOTICE)、変更表示を保持してください。歴史的な出典表示は、現在の実行時依存を意味しません。

## 現在も残る互換性の制約

パッケージを独立させても、取り込んだAPIの入力形式までは変わりません。担当候補を評価する関数には、次の制約が残っています。

| 入力または公開定数 | 現在の制約 |
| --- | --- |
| `requestedBy.kind` | `dot`または`orchestrator`が必須で、`requestedBy.id`は空にできない。`dot`は過去の入力形式に由来する依頼主体のラベルであり、XDGが起動するサービスではない。 |
| 作業の役割 | `implement`、`review`、`research`、`test`のいずれか。Nodeの担当候補APIにおける役割であり、XDGの統治ロール全体ではない。 |
| 作業と計画の対応 | `projectId`、`repoId`、`revision`、`scope`、`intent`、`role`が空でなく、作業と計画で一致すること。ほかの計画検証も適用される。 |
| `assignmentHeartbeatMaxAgeMs` | `60000`。渡されたエージェントの稼働確認時刻が古すぎないか調べる。 |
| `assignmentMaxCapacity` | `32`。処理容量に上限があり、現在と提案分の使用量を確認する。 |

公開APIと入力例は[パッケージのREADME](../../../packages/xdg-core/README.ja.md)を参照してください。`adviseAssignments`は、渡されたスナップショットから割り当てを提案します。主体の認証、稼働中の容量の予約、作業の実行、モデルの適格性評価は行いません。`evaluateReviewEvidence`も、マージの権限を発行しません。呼び出し側がそれらの操作を担当し、入力の出所を確認する必要があります。

Pythonパッケージは、レジストリ、契約、ポリシー、モデルの適格性、継続処理を提供します。Nodeパッケージは、取り込んだ評価関数を提供します。異なる機能を担当しており、一方のインストールにもう一方は必要ありません。

## 取り込んだ実装を更新・置換する

取り込み時点を固定しており、別リポジトリと自動同期はしません。変更案は、固定したテストと現在の公開APIに照らして比較します。どの動作を変えるか明示的に決め、有用な互換性の証拠を追加して、配布物の版を管理してください。

利用側が自身の実装から移行する場合は、配布物を固定し、入力を合わせ、動作を比較し、自分の導入環境を検証してから置き換え済みコードを削除します。実装同士が異なる進化をしていたら、自動的に一方を上書きしてはいけません。Hub側の移行にも独自のレビューと導入範囲があり、XDG自身の開発・リリースの前提条件にはなりません。
