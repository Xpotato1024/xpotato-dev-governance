# XDGドキュメント

[English](../README.md) | [日本語](README.md)

インストールと概要は、[プロジェクトのREADME](../../README.ja.md)から確認してください。
以下のすべてのガイドに英語版と日本語版があります。両者は同じ実装を説明します。
機械可読な正規の契約とポリシーは、引き続き[`governance/`](../../governance)で管理します。
コマンド名、ID、JSONのキー、ライセンス本文は翻訳しません。

## 導入・実行・運用

| ガイド | 内容 | English |
| --- | --- | --- |
| [単独利用の手順](standalone-workflow.md) | 宣言済み検証の実行、終了コード、別ホストへの継続処理の接続 | [Standalone workflow](../standalone-workflow.md) |
| [ローカルホスト](local-host.md) | 状態の永続化、外部の権限主体、作業獲得、再試行、独立した完了判定 | [Local host](../local-host.md) |
| [運用](operations.md) | スケジューリング、スキャンの健全性、復旧、運用上の境界 | [Operations](../operations.md) |
| [モデル実行](model-execution.md) | コマンド・HTTPのプロファイル、実際の通信、出力の扱い | [Model execution](../model-execution.md) |
| [適格性評価を使うホスト](qualified-host.md) | 適格性の証拠、制約付き選択、モデルを使用するホストの処理段階 | [Qualified host](../qualified-host.md) |
| [MCP](mcp.md) | ルートを固定した標準入出力サーバー、ツール、ホスト統合 | [MCP](../mcp.md) |

## 設計を理解する

| ガイド | 内容 | English |
| --- | --- | --- |
| [アーキテクチャ](architecture.md) | 役割、レイヤー、診断、信頼、責任の分担 | [Architecture](../architecture.md) |
| [契約とポリシー](policy-contracts.md) | 型付き契約、権限付与、保護対象の変更、証拠、延期 | [Contracts and policy](../policy-contracts.md) |
| [コンテキスト](context.md) | 範囲と依存関係に応じた取得、厳密なトークン数、無効化 | [Context](../context.md) |
| [継続開発](continuity.md) | 必須項目の不足、監査範囲、調停処理、終了条件 | [Continuity](../continuity.md) |
| [モデル割り当て](model-routing.md) | 作業クラス、日付付き候補カタログ、適格性評価の境界 | [Model routing](../model-routing.md) |
| [開発速度](velocity.md) | 引き渡しまでの速度、リスク予算、明示的に許可した不完全さ | [Velocity](../velocity.md) |
| [Hubとの統合境界](integration-boundary.md) | 独立した責任分担、固定した取り込み、将来のHub移行 | [Hub integration boundary](../integration-boundary.md) |

## XDGの開発・評価

| ガイド | 内容 | English |
| --- | --- | --- |
| [検証](verification.md) | テスト戦略、実行証拠、ソースのフィンガープリント、制限 | [Verification](../verification.md) |
| [開発受入](development-acceptance.md) | 機能と証拠の対応一覧、インストール後の利用シナリオ | [Development acceptance](../development-acceptance.md) |
| [性能](performance.md) | 再現可能な測定と宣言済みの予算 | [Performance](../performance.md) |
| [製品の範囲と今後の作業](roadmap.md) | 提供範囲、導入時の設定、任意の最適化 | [Product boundary and further work](../roadmap.md) |

エージェントを使った開発の指示は[エージェント向けガイド](../../AGENTS.ja.md)、独立した参照APIは
[NodeパッケージのREADME](../../packages/xdg-core/README.ja.md)を参照してください。

## 日英版の保守

動作、コマンド、文書に記載した制限を変える場合は、同じ変更で両言語版を更新してください。
例、機械識別子、主張する範囲を揃え、各ページ上部の言語リンクから対応する版を比較できます。
生成された契約と規範レコードが正規の情報であり、翻訳した説明文を別のポリシー源にはしません。

XDGは[Apache License 2.0](../../LICENSE)で提供します。
著作権等の表示と取り込んだコードの出典は、[NOTICE](../../NOTICE)と
[PROVENANCE.json](../../packages/xdg-core/PROVENANCE.json)に記録しています。
