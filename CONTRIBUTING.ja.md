# XDGへの貢献

[English](CONTRIBUTING.md) | [日本語](CONTRIBUTING.ja.md)

脆弱性が疑われる場合は[非公開の報告手順](SECURITY.ja.md)を使ってください。

再現可能な不具合、未実装の機能、改善提案は
[Issue](https://github.com/Xpotato1024/xpotato-dev-governance/issues)に記載してください。
期待する動作、実際の動作、XDGのバージョンまたはコミット、最小限の再現例を含めます。
報告から認証情報や非公開のプロジェクトデータを取り除いてください。

## 準備と変更の検証

[AGENTS.ja.md](AGENTS.ja.md)と、変更に関係する
[ドキュメント](docs/ja/README.md)を確認してください。
XDG自身の開発にも、XDGの開発統治レジストリを使用します。
受け入れ検証済みの環境はLinuxとWindows上のWSLです。
このリポジトリの開発には[uv](https://docs.astral.sh/uv/getting-started/installation/)、
Git、Node.js 24以降、npmが必要です。uvがPython 3.12と開発用の環境を管理します。

```sh
git clone https://github.com/Xpotato1024/xpotato-dev-governance.git
cd xpotato-dev-governance
uv sync --locked --extra dev --python 3.12
uv run --locked --extra dev xdg --root . validate
uv run --locked --extra dev xdg --root . context --path README.md
uv run --locked --extra dev xdg --root . plan --stage local
uv run --locked --extra dev xdg --root . verify --stage local
```

`context --path`には、変更するファイルを指定します。
`uv sync`はこのチェックアウトを編集可能な形式で導入し、`uv run`は有効化の操作なしにその環境を選びます。
コミット済みの`uv.lock`で開発用の依存パッケージの版を固定します。
依存関係を変える場合は`uv lock`で更新し、`pyproject.toml`と併せてレビューしてください。
`dev`には、別環境へインストールして検証するためのパッケージ作成ツールを含みます。
Pull Requestを作成する前に、定義済みのPR検証計画を実行し、変更の説明に結果を添えます。

```sh
uv run --locked --extra dev xdg --root . verify --stage pr
```

この計画には、別環境にインストールしたPythonパッケージと、梱包したNodeパッケージの
利用側検証が含まれます。検証記録とログは`.evidence/`に保存されます。
これらはローカルで得た観測であり、独立したレビューや権限の確認は別途必要です。
秘密鍵、プロバイダーの認証情報、ホストのデータベース、実行時の生成物はコミットしないでください。

## レビューしやすい変更にする

- 問題、変更後に期待する動作、検証方法を説明します。
- 実装、ポリシー、独立した受け入れ判定の責任分離を維持します。
  テスト成功やエージェントの完了報告だけでは、リリースは許可されません。
- 契約と生成物の整合性を保ちます。実際に確認した動作上の不具合には、意味のある
  回帰検証を追加します。文章だけの変更に、その文章を繰り返すだけのテストは不要です。
- 英語版と日本語版を同時に更新します。コマンド名、スキーマのキー、レコードIDは変更せず、
  両言語で同じ実装を説明します。
- 宣言した範囲内で作業します。必須の不足は黙って削除せず記録し、任意の改善と
  リリース要件を区別します。

## 読み手が使えることを確認する

文書を変更するときは、誰が読み、どの疑問や最初の作業を解決するのかを決めます。
[初回利用ガイド](docs/ja/getting-started.md)から読み進める人に、開発中の会話や別のアプリケーションの知識を要求しないでください。
実装の識別子や移行の経緯は、それぞれに適した参照資料へ置きます。

受け入れ検証では、リンク、日英の対応、図の更新状態、公開ガイドから抜き出した実行例を確認します。
それに加え、独立した読み手がガイドを完了し、検証の成功が何を意味し、何を許可しないか説明できることを確認します。
誤解した点と確認対象のリビジョンを記録してください。リンク検査の合格で、このレビューを代替してはいけません。
この受け入れ条件をCON-007で定めています。

プロジェクトの初期化でコピーされるのは、`bootstrap: true`を付けたレコードだけです。
プロジェクト固有の判断や権限付与には、この指定を付けないかfalseを明示します。
開発者が選んだモデルやリポジトリのパス構成を、他プロジェクトの初期値として引き継がないでください。

## ライセンスと取り込んだコード

本プロジェクトへの収録を意図して提出する貢献には、
[Apache License 2.0](LICENSE)の貢献に関する条項と、該当する場合は別途の合意が適用されます。
外部から取り込むコードの帰属表示とライセンス表示を保持してください。

取り込んだコードには、固定した[出典記録](packages/xdg-core/PROVENANCE.json)、
[ライセンス](packages/xdg-core/licenses/hub/LICENSE)、
[NOTICE](packages/xdg-core/licenses/hub/NOTICE)があります。
取り込んだファイルの変更を記録し、変更を明示する表示を保持してください。
固定したソースを、更新され続けるブランチからの自動同期に置き換えないでください。

GitHubリポジトリの公開やローカルでの配布物のビルドは、PyPIやnpmへの公開を意味しません。
Nodeパッケージの`private: true`は、誤ったnpm公開を防ぐための設定です。
