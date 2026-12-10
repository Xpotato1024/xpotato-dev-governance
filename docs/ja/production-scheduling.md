# 有限の資源から開発スケジュールを組む

[English](../production-scheduling.md) | [日本語](production-scheduling.md)

複数の開発作業がワーカー、モデルのアカウント、GPU、レビュアーを共有するときの案内です。
XDGは残る工程を台帳に保持し、開始・終了時刻を計算し、別の検証器で制約を確認してから資源を予約します。
実行には、それとは別にホストの権限確認が必要です。納期予測には後続の検証やレビューも含めます。
スケジュールの成立やワーカーの終了だけでは、製品を完成扱いにしません。

## まず計画を試す

XDGのチェックアウト内で、次の例を実行します。作業コマンドは起動せず、計画と検証だけを行います。

```sh
uv sync --locked --extra dev --python 3.12
uv run --locked --extra dev xdg production plan --input examples/production-plan.json --output /tmp/xdg-plan.json
uv run --locked --extra dev xdg production verify-plan --input examples/production-plan.json --plan /tmp/xdg-plan.json
```

例の時刻はepochゼロを起点とする秒数です。実際の日付や納期の約束ではありません。
AとBは資源R1を共有し、CはR2とBの検査合格を必要とします。優先度と希望納期は同じです。

| 工程 | 資源 | 依存 | 開始 | 終了 |
| --- | --- | --- | ---: | ---: |
| B | R1 | なし | 0 | 1 |
| A | R1 | なし | 1 | 11 |
| C | R2 | Bの`check_pass` | 1 | 11 |

この例では全工程の終了が11秒、算出した下界も11秒になります。Aを先にするとBとCが遅れます。
標準の決定論的な直列スケジュール生成法は、一工程ずつ計画へ配置します。実行まで直列になるわけではありません。
選択に使った優先度や後続経路長を出力しますが、一般の問題で最適解を保証するとは宣言しません。

`verify-plan`は別の制約検証器です。`valid: true`は、入力との結び付きとモデル化した制約を満たす意味です。
`permission_granted`と`program_completion_authorized`は、どちらも`false`のままです。
`feasible`は資源と依存の面で実行可能という意味で、希望納期を守れる約束ではありません。
`order_completion`と各オーダーの`due_at`を比較し、`objective.weighted_tardiness`も確認してください。

拒否される計画も確認します。R1でAとBが重なるよう、意図的に変更します。

```sh
uv run --locked --extra dev python - <<'PY'
import json
from pathlib import Path
plan = json.loads(Path('/tmp/xdg-plan.json').read_text())
next(row for row in plan['reservations'] if row['operation_id'] == 'A').update(start=0, end=10)
Path('/tmp/xdg-overlap.json').write_text(json.dumps(plan))
PY
uv run --locked --extra dev xdg production verify-plan --input examples/production-plan.json --plan /tmp/xdg-overlap.json
```

終了コードは1となり、`renewable capacity exceeded: R1 at 0`が出ます。
無効なコピーは破棄し、最初に示した二つのXDGコマンドで`/tmp/xdg-plan.json`を再生成・再検証すると、正しい11秒の計画が得られます。
図や成功宣言を書き換えても、予約の競合は解消しません。

時間を制限した最適化は、`plan`に`--method cp-sat --solver-seconds 1`を追加して試せます。
OR-Toolsは任意の`optimization`依存で導入でき、開発用の`dev`にも含まれます。
時間切れ、未対応の制約、ソルバー未導入は明示し、可能な場合は別途検証した代替計画を返します。
`UNKNOWN`は、その納期が不可能だという証明ではありません。

## 工程と資源を記述する

[入力例](../../examples/production-plan.json)は、そのまま実行できるJSONです。
計画時刻はUTC epochの整数秒です。`duration_s`は正の整数秒、不明なら`null`とし、
`setup_s`はゼロ以上の整数秒にします。区間は`[start, end)`で、不明な作業をゼロ時間扱いにしません。生産管理データには独自のスキーマバージョンがあります。

| レコード | 記録する内容 |
| --- | --- |
| 生産オーダー | 対象、ソースとリビジョン、範囲の版、必須基準ID、優先度、希望納期、実装に関与した主体。 |
| 工程 | 所属オーダー、対象基準、工程種別、必要な先行イベント、利用できる実行方式。 |
| 実行方式 | 主体、正確なプロファイル、所要時間・段取り時間、資源要求、適格性の観測。モデルには評価証拠も指定。 |
| 資源 | 共有ID、有限容量、カレンダーの例外。並列使用枠、消費予算、移動窓の開始回数枠を区別。 |
| 未展開の計画項目 | 必須だが工程化できていない範囲、担当者、調査予算、次回確認時刻。 |
| 予約 | 工程と実行方式、時間区間、実行状態、予約を固定するか。 |

同じGPU・アカウント・ワーカーを共有する箇所では、同じ資源IDを使います。
書き込みには、容量1の排他的な作業場所資源が必要です。別のworktreeは別資源にできますが、
同じチェックアウトを複数の資源IDで表現する設定はローカルアダプターが拒否します。
ホスト設定にも、主体ごとの共有資源と各プロファイルの最小資源要求を記述します。

すべての必須基準を、工程または明示的な未展開の計画項目へ結び付けます。
未展開項目があれば`scope_complete: false`となり、確信のある納期予測から消してよいことにはなりません。
依存は`artifact_ready`、`check_pass`、`independent_acceptance`を区別します。
レビューは成果物の準備から開始でき、自分自身の承認を先に要求する循環を避けられます。
レビュー・監査・提供の担当には、その対象の既知の実装者と、計画で選んだ将来の実装者を割り当てません。

仕掛かり数（WIP）は、投入した**オーダー**で数えます。検証・レビュー・手直しは同じ枠を使います。
実装プロセスが終了しても枠は解放せず、独立した権限によるオーダー受け入れで解放します。

## 予約から実行へ接続する

```mermaid
flowchart TD
  O["Orders and unresolved scope"] --> P["Finite-capacity plan"]
  R["Resources and calendars"] --> P
  P --> V["Independent schedule checker"]
  V --> S["Atomic reservations"]
  S --> D["Dispatch authorization"]
  G["External policy and qualification"] --> D
  D --> E["Parallel execution"]
  E --> A["Independent review and acceptance"]
  E --> L["Attempts and uncertain executions"]
  A --> L
  L --> P
```

生産台帳、実行設定、信頼ストア、ポリシーは、すべての候補チェックアウトの外に置きます。
これらはホスト管理の入力です。候補側のファイルが`eligible: true`と書いても、実行権限は生まれません。

1. `production import --input HOST_PROBLEM --database HOST_DATABASE`で工程全体を登録します。
   既存データの更新はAPIが指定する現行バージョンに結び付けます。登録済みの工程や必須範囲を黙って削除できません。
2. `production snapshot --program ID --database HOST_DATABASE`を読み、その正確な状態から計画します。
   `production commit-plan --plan PLAN --program ID --database HOST_DATABASE --expected-version VERSION`が
   検証と予約を一体で確定します。同じ世代に対する競合更新が両方とも成功することはありません。
3. `ProductionExecutor`または`production run`に、`--config`、`--policy`、`--trust-dir`を指定します。
   実行直前にソース、権限、プロファイル、モデルの適格性、実際の資源占有を再確認します。
   この実行ループは制限付きの再計画も行い、`--max-parallel`でローカルプロセス数を制限します。
4. `production status`、`production health`、`production events`、`production attempts`で状況を確認します。
   定期サービスから`production scan`を呼び、独立した監視側から稼働状態を確認します。
   走査の停止や遅延は、ワーカーの会話とは別の場所で検出する必要があります。

設定とAPIの詳細は[ホストリファレンス](production-reference.md)にあります。
統合試験では、実際の並列コマンド、署名付きレビュー、別のオーダー受け入れ、再起動を実行します。
チェックアウトから同じ試験を再現するには、次を使います。

```sh
uv run --locked --extra dev python scripts/production_journey.py /tmp/xdg-production-journey
```

毎回、新しい保存先を指定してください。このコマンドは`uv`が選んだ環境を検査し、`installed_module`に読み込み元を返します。
全体の`scripts/acceptance.py`では、別途ビルド・インストールしたwheelからも同じ試験を実行します。
この試験の独立した主体と計算例が示すのは接続動作です。
商用モデルの適格性や、利用者の環境で長期常駐が成立していることの証明にはなりません。

## 納期予測と約束を区別する

```sh
uv run --locked --extra dev xdg production forecast --input examples/production-plan.json --plan /tmp/xdg-plan.json --data examples/production-forecast-data.json --simulations 200 --seed 0 --output /tmp/xdg-forecast.json
uv run --locked --extra dev xdg production assess --input examples/production-plan.json --plan /tmp/xdg-plan.json --forecast /tmp/xdg-forecast.json --order example --due-at 12 --min-probability 0.9
```

この例の時間分布は説明用の仮定です。予測は`conditional`、校正状態は`uncalibrated`、
納期を約束するための判定は`unsupported`、終了コードは1になります。理由は、条件付きの納期内確率の不足、
学習に使っていない実績による校正の不足、最後の提供工程がないことの三つです。
`scope_complete: true`は登録した基準の被覆、`delivery_scope_complete: false`は納品時の受け入れが未モデル化であることを表します。
`supported`と`reasons`を読み、判定が支持されても実行や確約の権限は生まれない点を確認してください。
シミュレーションの90%点を計算できても、
実際に90%の確率で当たる証拠にはなりません。

予測では、資源とWIPの制約を含む残工程全体を再計算します。時間を標本化する際も、基準計画で選んだ
実行方式と優先順を維持し、シミュレーションの未来を見てから都合のよいモデルへ乗り換えることを避けます。
共通障害によって複数の工程が同時に遅れるシナリオも指定できます。
失敗、時間切れ、途中までしか観測できていない実行、未完了の校正対象も保持し、不明な長時間側を成功扱いしません。
実行中の工程には、根拠のある残り時間の推定が必要です。

校正には、モデル・データ・ポリシー・作業種類・プロファイル・範囲が対応した、学習に使っていない予測と実績の組を使います。
予測の発行時刻、ソースの一致、学習データへの混入、二項分布による保守的な被覆率の下限を確認します。
入力に`calibrated: true`と書くだけでは通りません。判定に根拠があっても、納期の確約には別のポリシー認可が必要です。
最初の約束と、それを明示的に置き換える決定は追記で保持します。後日の予測で元の納期を書き換えません。
入力が変われば、古い判定は無効になります。

## 障害と完了の境界

リース切れはプロセス停止の証明ではありません。送信結果の不明、外部処理の結果が分からない時間切れ、
暫定的な`not_found`では資源を保持します。永続化した同じリクエストIDで再送できるのは、
実行器の冪等性、または遅れて元の要求が実行される可能性を排除した事実が確認できた場合です。
別の資源を使う作業は続けられます。実行中の工程は見積終了時刻を過ぎても資源を占有し、見積だけで解放しません。

書き込みが成功すればソースの版が変わります。旧ソースの検証と受け入れは再開します。
読み取りだけのはずの処理がソースを変えた場合は失敗です。ローカルアダプターはサンドボックスではなく、
OSによる隔離と独立した資格情報は導入先で用意する責任があります。

生産台帳だけで開発目標を完成扱いにはしません。既存の必須要件、監査、発見事項、独立した製品完了承認が引き続き必要です。
[実装状況](implementation-status.md)、[継続と完了](continuity.md)、[工学的な設計](design/production-scheduling.md)も参照してください。
