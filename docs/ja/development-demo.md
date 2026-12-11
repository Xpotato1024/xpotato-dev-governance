# 実例で確かめる、検査に合格しても再レビューが必要な変更

[English](../development-demo.md) | [日本語](development-demo.md)

検証を終えた変更を引き継ぐ開発者向けのデモです。
[PR #21](https://github.com/Xpotato1024/xpotato-dev-governance/pull/21)では、
MCPサーバーが常にバージョン `0.4.1` を返す不具合を修正しました。
修正前後のコードに同じ検査をかけ、レビュー後に動作を変えずにファイルを編集してみます。

## デモを実行する

LinuxまたはWindowsのWSLで、Bash、Git、[uv](https://docs.astral.sh/uv/getting-started/installation/)を使います。
空のディレクトリで以下を実行します。[デモ用スクリプト](../../examples/development_demo.py)を含む
履歴付きのクローンがあれば、リポジトリのルートで最後の行だけを実行してください。

```sh
git clone --branch v0.4.6 https://github.com/Xpotato1024/xpotato-dev-governance.git
cd xpotato-dev-governance
uv run --locked --python 3.12 python examples/development_demo.py
```

スクリプトはコミット `5077e99` と `34202a6` から `devgov/mcp.py` を読み出し、
**同じ環境にインストールしたXDG**で両方を動かして、この修正の効果を調べます。
リリースのソースアーカイブにはGitの履歴がありません。どちらかのコミットがない場合も、上記の方法でクローンしてください。
クローンとPython環境を用意した後は、`uv run` の直後に `--offline` を加えるとオフラインでも再実行できます。
AIのアカウントやNode.jsは不要です。

## 結果を読む

XDG 0.4.6での実行結果です。修正後と編集後のバージョンには手元の環境の値が入ります。

```text
before  MCP=0.4.1  verify=failed  completion=False
fixed  MCP=0.4.6  verify=pass  completion=False
new process  reviewed=True  next=audit  completion=False
edited  MCP=0.4.6  verify=pass  completion=False
same HEAD=True  reviewed=False  receipt_invalidated
evidence binding mismatch: source_sha256
```

1. `verify` で、MCPの初期化応答に含まれる版とパッケージ情報の版を照合します。
   修正後は合格します。ローカル検査だけでは開発の完了を承認できません。
2. デモでは、この要件に対するレビュー結果に署名し、`host ingest` で登録します。
   別プロセスの `host status` が同じSQLiteデータベースを開くと、レビュー結果と未完了の監査を確認できます。
3. コメントを1行追加しても、再検査は合格し、Gitのコミットも同じです。
   ファイルの内容が変わったため、`host sync` が以前のレビューを無効にし、この要件を再確認の対象に戻します。
   その理由を `host events` で確認できます。

デモは終了時に一時プロジェクト、データベース、鍵を削除します。
同じOSユーザーが実装者とレビュアーを模擬し、署名によって[レビューとソースの対応](local-host.md)を確かめます。
人間によるレビュー、マージ、リリースは行いません。ほかの完了条件は[継続開発と完了判定](continuity.md)を参照してください。
