# XDGへの貢献

[English](CONTRIBUTING.md) | [日本語](CONTRIBUTING.ja.md)

再現可能な不具合、未実装の機能、改善提案は
[Issue](https://github.com/Xpotato1024/xpotato-dev-governance/issues)に記載してください。
期待する動作、実際の動作、XDGのバージョンまたはコミット、最小限の再現例を含めます。
報告から認証情報や非公開のプロジェクトデータを取り除いてください。

## 準備と変更の検証

[AGENTS.ja.md](AGENTS.ja.md)と、変更に関係する
[ドキュメント](docs/ja/README.md)を確認してください。
XDG自身の開発にも、XDGの開発統治レジストリを使用します。
受け入れ検証済みの環境はLinuxとWindows上のWSLです。
このリポジトリの開発にはPython 3.10以降、Git、Node.js 24以降、npmが必要です。

```sh
git clone https://github.com/Xpotato1024/xpotato-dev-governance.git
cd xpotato-dev-governance
python3 -m venv .venv
.venv/bin/python -m pip install ".[dev]"
.venv/bin/xdg --root . validate
.venv/bin/xdg --root . context --path README.md
.venv/bin/xdg --root . plan --stage local
.venv/bin/xdg --root . verify --stage local
```

`context --path`には、変更するファイルを指定します。
Debian/Ubuntuで`ensurepip`が利用できない場合は、`python3-venv`パッケージを導入するか、
導入済みの`uv`で`uv venv --seed .venv`を実行してください。
Pull Requestを作成する前に、定義済みのPR検証計画を実行し、変更の説明に結果を添えます。

```sh
.venv/bin/xdg --root . verify --stage pr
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

## ライセンスと取り込んだコード

本プロジェクトへの収録を意図して提出する貢献には、
[Apache License 2.0](LICENSE)の貢献に関する条項と、該当する場合は別途の合意が適用されます。
外部から取り込むコードの帰属表示とライセンス表示を保持してください。

Hub由来のコードには、固定した[出典記録](packages/xdg-core/PROVENANCE.json)、
[ライセンス](packages/xdg-core/licenses/hub/LICENSE)、
[NOTICE](packages/xdg-core/licenses/hub/NOTICE)があります。
取り込んだファイルの変更を記録し、変更を明示する表示を保持してください。
固定したソースを、更新され続けるブランチからの自動同期に置き換えないでください。

GitHubリポジトリの公開やローカルでの配布物のビルドは、PyPIやnpmへの公開を意味しません。
Nodeパッケージの`private: true`は、誤ったnpm公開を防ぐための設定です。
