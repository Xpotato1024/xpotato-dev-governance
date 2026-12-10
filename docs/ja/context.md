# 作業範囲に応じたコンテキストと厳密なトークン予算

[English](../context.md) | [日本語](context.md)

`Registry.context(paths, record_ids, budget)`は、指定範囲にある有効なレコード、推移的な依存関係、全体ポリシーを選択します。
置き換え済みの決定はIDで取得できますが、すべてのタスクに含めることはありません。
フレームワーク参照は、正規のセクションまたは入れ子のレコードに解決します。
必須の依存関係が不足する場合や上限を超える場合は失敗し、規範ルールを情報の欠ける要約で代用することはありません。

`xdg packet --task task.json --max-tokens 16000`は、バージョン付きタスクエンベロープを追加します。

```json
{
  "schema_version": 1,
  "id": "TASK-123",
  "goal": "Implement the approved CSV round trip",
  "base_revision": "BASE_GIT_COMMIT",
  "revision": "CANDIDATE_GIT_COMMIT",
  "snapshot": "CURRENT_REGISTRY_SHA256",
  "target_id": "product",
  "actor": "worker-a",
  "role": "worker",
  "risk_profile": "standard",
  "paths": ["src/csv.py"],
  "requirement_ids": ["REQ-PROJECT"],
  "check_ids": ["CHK-PROJECT"],
  "authorization_ref": "HOST_AUTHORIZATION_RECEIPT"
}
```

XDG自身のIDではなく、対象プロジェクトのIDと検証計画を使用してください。
`snapshot`は`xdg validate`の出力と一致する必要があります。
`authorization_ref`は認可との結び付きを示す参照であり、権限付与そのものではありません。
実行時には引き続き、信頼済みポリシー評価器を経由します。
該当する検証を省略すると、パケットの構築は失敗します。

既定の`tiktoken:cl100k_base`アダプターは、そのエンコーディングを使って、正規化してシリアライズしたペイロードのトークン数を厳密に数えます。
すべてのベンダーのトークナイザーを再現するものではなく、プロバイダー内部の非公開フレーミングも含めません。
必要に応じて互換性のある厳密なトークナイザーを指定するか、任意の`local-tokenizers`依存を導入して
`tokenizers-file:/absolute/tokenizer.json`を指定してください。
トークナイザーファイルのハッシュは、計数方法を識別する情報に含まれます。
ホストのモデル選択では、シリアライズした入力のトークン数に加え、出力用と明示したフレーミング用の容量を確保します。

パケットには、内容でアドレス指定するマニフェストが含まれます。
`manifest`メンバーを保存して`--previous manifest.json`で渡すと、変更・削除されたチャンクIDと、リビジョン・ポリシーによる無効化を取得できます。
`xdg chunk record:CON-001 --sha256 HASH`は、期待するハッシュに一致する現在のチャンクだけを取得します。
古いハッシュでは失敗します。履歴の取得は明示的に指定します。

`benchmark-context`は、`paths`と`expected_ids`を持つ独立したタスクフィクスチャを受け取ります。
必須IDの再現率、選択されたレジストリと全体のトークン数、遅延を測定します。
期待するレコードが一つでも欠ければ失敗し、固定の削減率は前提としません。
`scripts/benchmark_product.py`は、このリポジトリで宣言したフィクスチャを実行し、観測したp95の時間をバージョン管理された製品予算と比較します。
これは既知の依存関係を取得できることの検証であり、将来の任意のタスクに対する意味上の完全性の検証ではありません。
