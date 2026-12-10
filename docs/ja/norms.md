# 方針に独立した受け入れを必須にする

[English](../norms.md) | [日本語](norms.md)

このガイドは、XDG を実行ホストやリリースホストに組み込む管理者向けです。
初めて読む人が公開ガイドを理解できるかなど、テストの成功だけでは確かめられない
要件を、規範の受け入れゲートにします。ホスト側で
[ポリシー、主体、権限](policy-contracts.md)を管理していることが前提です。

## 検査方法の一覧を確認する

プロジェクトと外部ポリシーのパスを置き換えて実行します。

```sh
xdg --root /work/project norms --policy /srv/xdg/policy.json
```

このコマンドに署名鍵は不要です。`status: configured` は、ポリシーに規範と
検査方法が登録されていることを示します。`coverage_claim: declared_norms_only`
は、一覧の対象が登録された規範に限られることを示します。必要な要件がすべて
登録されているとは判定しません。このコマンドで実行権限は付与されません。

`norms` と `required_norms` の両方とも存在しない既存ポリシーは、
`status: not_configured` を返します。既存の権限判定は使えますが、規範を網羅した
という結果にはなりません。片方のフィールドだけを追加した場合、未知のモード、
未登録の必須規範 ID がある場合は、設定エラーになります。

## 信頼するポリシーに規範を追加する

ホストが管理するポリシーに、次のフィールドを追加します。既存の権限、リスク区分、
保護対象パス、その他の必須ゲートも維持します。この例では、PR とリリースの操作に
署名付きの文書検査結果と読者レビューの両方を必須にします。ローカルの段階には
必須の規範を指定していません。

```json
{
  "required_gates": {
    "local": [],
    "pr": ["documentation-structure"],
    "release": ["documentation-structure"]
  },
  "norms": {
    "public-guide": {
      "statement": "Public guidance can be used without private development history.",
      "source_ref": "framework#/documentation",
      "mode": "hybrid",
      "check_ids": ["documentation-structure"],
      "criteria": [
        {
          "id": "reader-journey",
          "statement": "A new reader completes the first-use path and explains its result and limits.",
          "languages": ["en", "ja"]
        }
      ]
    }
  },
  "required_norms": {
    "local": [],
    "pr": ["public-guide"],
    "release": ["public-guide"]
  }
}
```

| モード | 必要な定義 | その段階で必須の場合 |
|---|---|---|
| `mechanical` | `check_ids` は空にせず、`criteria` は空にする | 指定した署名付き検査がすべて成功する必要があります。 |
| `independent` | `check_ids` は空にし、`criteria` は空にしない | すべての基準に、有効な独立受け入れが必要です。 |
| `hybrid` | 両方のリストを空にしない | 機械検査と独立受け入れの両方が必要です。 |
| `unmapped` | 両方のリストを空にする | 規範を検査する方法がポリシーで定義されるまで、操作を止めます。 |

各規範には、例にある五つのフィールドだけを指定します。各受け入れ基準には
`id`、`statement`、空でも重複でもない `languages` の三つを指定します。
検査 ID はポリシーの `required_gates` にも登録します。`required_norms` には、
空のリストを指定する段階も含め、定義済みのすべての段階を記載します。
その段階では必須にしていない規範も一覧に表示されますが、その操作は止めません。

規範と受け入れ基準の本文が、レビューで判断する内容を定めます。`source_ref` は
出典の記録です。XDG がその参照先を取得したり、文章の意味を解釈したりすることは
ありません。本文だけで基準が分かるように記述し、意味が変わったら信頼する
ポリシーを更新します。この機能は、自然言語で書かれた原則間の矛盾を検出しません。

## 独立したレビューを集める

1. ホストが、プロジェクト、対象、リビジョン、ポリシーのスナップショット、
   ソース全体のダイジェスト、操作、段階、対象パス、レコード ID、実装者全員の
   ID を確定します。文書だけのダイジェストではなく、実行ホストが使うソース全体の
   スナップショットに合わせます。
2. ランナーが、機械検査の署名付き `verification` レシートを
   `request.gate_receipts` に渡します。単なる `pass` フィールドでは通りません。
3. 対象の実装に関わっていないレビュアーが、指定されたすべての言語で各基準を確認し、
   レビュー記録を保存します。その主体には `independent_reviewer` ロールに加え、
   対象、パス、レコード、段階、リスク区分を含む `accept` 権限が必要です。
4. レビューで受け入れられた後に、レビュアーが管理する署名処理で、基準ごとに一つの
   `norm_acceptance` レシートを作ります。`evidence_ref` は保存した記録の場所、
   `evidence_sha256` はその実際のバイト列のハッシュです。

次の例は、信頼するホストがポリシーと漏れのない操作要求を準備済みで、独立した
レビュー記録も保存済みであることを前提にしています。署名処理は、レビュアーが
署名主体を管理できる環境で実行します。コード例には
[Python アプリケーション用の環境](integration-boundary.md)を使います。

```python
import hashlib
import json
from pathlib import Path

from devgov.norms import norm_acceptance_binding
from devgov.policy import EvidenceAuthority

policy = json.loads(Path("/srv/xdg/policy.json").read_text())
request_path = Path("/srv/xdg/request.json")
request = json.loads(request_path.read_text())
artifact = Path("/srv/xdg/evidence/reader-review.json")
payload = {
    **norm_acceptance_binding(policy, request, "public-guide", "reader-journey"),
    "status": "accepted",
    "evidence_ref": str(artifact),
    "evidence_sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
}
authority = EvidenceAuthority("/srv/xdg/trust", candidate_root="/work/project")
receipt = authority.sign("reviewer", payload, ttl_s=3600)
request["acceptance_receipts"] = [receipt]
request_path.write_text(json.dumps(request, ensure_ascii=False))
```

基準が複数ある場合は、そのすべてのレシートを `acceptance_receipts` に集めます。
一つのレシートで別の基準を満たすことはできません。補助関数は、定義、対象範囲、
実装者のハッシュを計算し、指定された言語を並べ替えます。レビューの実施や承認は
行いません。署名者は `status: rejected` も記録できますが、そのレシートで
ゲートを通すことはできません。

## 操作の直前に判定する

```sh
xdg --root /work/project policy-check --policy /srv/xdg/policy.json --request /srv/xdg/request.json --trust-dir /srv/xdg/trust
```

終了コード `1`、`allowed: false` の場合は、要求した操作を止めます。
`norm_assessment.reasons` と基準ごとの状態で、不足、無効、検査方法が未定義の
要件を確認します。終了コード `0`、`allowed: true` は、渡された操作要求が、
判定時点で選択したポリシーを満たしたことを意味します。ホストは実際の操作の
直前にこの判定を適用し、`valid_until` の期限も守る必要があります。
`program_completion_authorized` は引き続き `false` です。

`policy-check` は、操作要求に渡された結び付き情報を判定します。現在の Git
リビジョンやソースのダイジェストの再計算、変更ファイルの検出、実装者全員の
台帳の作成は行いません。信頼するホストが実際の候補からこれらを取得し、操作の
直前に想定した HEAD と現在の HEAD が一致することを確認します。ソースや権限が
変わった場合は再判定します。呼び出し側が「このダイジェストが現在のソース」と
偽って申告した場合、レシートへの結び付けだけでは見抜けません。

`PolicyEngine.evaluate_host_action()` にも `evaluate()` と同じゲートが適用されます。
既存の操作範囲に応じた権限、保護対象変更への独立した承認、免除できない条件、
その他の必須ゲートも適用されます。`xdg verify` だけで独立受け入れやリリース権限が
発行されることはありません。

ローカルホストで対象を完了にする場合は、信頼する
[`completion_contexts` の対象別設定](local-host.md)も用意します。ホストはこの範囲を
使って、完了処理の実行開始、署名付き完了の取り込み、後続のスキャンを判定します。
リリース権限者の署名する完了ペイロードに、コンテキストのハッシュと必須の
検査・受け入れレシートを含めます。以前からポリシーを適用していたホストでは、
この設定の移行と、結び付きのない古い完了レシートの再発行が必要です。再起動時に
設定を省いても、登録したポリシーの適用要件は無効になりません。
`completion_policy_mode` で、この制御と明示的な旧方式の認証だけの受け入れを区別できます。

## 受け入れを取り直す条件

レシートは、プロジェクト、対象、リビジョン、ポリシーのスナップショット、
ソース全体のダイジェスト、段階、操作、規範の完全な定義、基準 ID、指定された言語、
並べ替えた対象パスとレコード ID、並べ替えた実装者 ID に結び付きます。
結び付いた内容が変わると無効になります。この版では、文書以外のソース変更でも
ガイドの受け入れを取り直します。文書だけを対象にした再利用には対応していません。
レシートとレビュアーの権限の有効期限が、どちらも `valid_until` の上限になります。

不足、重複、未知、改変、期限切れ、権限を取り消された主体による署名、自己受け入れが
ある場合は、ゲートを通りません。必須の規範がある操作では、実装者リストを空に
できません。実在する実装者や必要なファイルをホストが省略したかどうかは、XDG には
分かりません。漏れのない入力を渡す責任は、信頼するホストにあります。

ポリシーと署名鍵は候補コードのチェックアウト外に置きます。アカウントとプロセスを
隔離して、実装者がレビュアーの鍵を読めないようにし、信頼できない PR ジョブには
鍵を渡しません。HMAC は、設定した署名者による申告であることを確認します。
理解の正しさや実際の独立性を証明したり、参照された記録を保存・検査したりは
しません。これらはホストの責任です。ホストは記録を利用するときに、保存された
成果物とダイジェストを照合します。この設定だけで GitHub のブランチ保護が
構成されたり、ホストを通らない操作が制御されたりすることはありません。

## 必須規範の登録漏れを見つける

次の二つのコマンドは、プロジェクトのルートから実行します。二つ目のパスは外部ポリシーに合わせます。

```sh
xdg norm-catalog --stage pr --stage release --pretty
xdg norms --policy /srv/xdg/policy.json --check-framework --pretty
```

最初のコマンドは、原則と文書規範の原文から `norm_catalog` の候補を作ります。XDG 自身では14原則と文書規範8件です。各項目に `source_ref`、`statement`、`required_stages` があります。管理者が適用段階を確認し、承認した目録を外部ポリシーに保存してください。候補の出力だけで規範や権限は変わりません。

二つ目は、原典の追加・削除・参照や文言の変更を `framework_comparison` に示します。さらに `coverage.stages` で、外部目録と `required_norms` を両方向に照合し、検査の登録も確認します。目録がなければ網羅性は未設定です。`--check-framework` を付けた場合、未設定や原典との不一致でも終了コード1を返します。

目録があると `coverage_claim` は `host_catalog_only` です。目録からの登録漏れや未分類は、その段階での操作を拒否します。原典との比較は独立した検査です。原典の一致を公開条件にする場合は、この検査を署名対象の必須ゲートに含めてください。目録の一致は個別の受け入れ証拠を代替しません。[マージの手順](l0.md)も参照してください。
