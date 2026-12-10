# 評価済みモデルを保存した作業へ接続する

[English](../qualified-host.md) | [日本語](qualified-host.md)

[モデルのプロファイル](model-execution.md)と[ローカルホスト](local-host.md)を理解した組み込み担当者向けの説明です。保存した作業キュー、モデル構成がその作業を行えるという評価証拠、作業を実行する権限の三つを接続します。

設定例は、利用側で用意する項目を示します。末尾の認証情報不要の例は実行可能で、LLMの代わりに小さなPythonの模擬処理を使います。有料アカウントなしで、選択とレビュー待ちの状態を確認できますが、実際のモデルが適格だと証明するものではありません。検証を一度動かしたい場合は[はじめて使う](getting-started.md)を使ってください。

`xdg host run --routing /absolute/host-state/routing.json` は、タスク選択、独立した適格性評価、実際のプロバイダー実行、永続的なレビューキューを接続します。ルーティングファイル、実行ポリシー、権限者の鍵、ホストデータベースは、候補チェックアウトの外に置きます。ホストを動かすPython環境にXDGをインストールしてください。ホストは、同じインタープリターの `devgov.execution` モジュールを呼び出します。

## 割り当ての設定ファイルを準備する

ルーティングファイルは、実行する段階、利用できる構成、それを裏付ける評価、現在の利用可能性をホストへ伝えます。5つの必須フィールドがあります。

| フィールド | 内容 |
| --- | --- |
| `schema_version` | `1` |
| `phases` | 上限付きモデル要求または決定的なコマンドプロファイルを含む、ホストのフェーズ設定 |
| `profiles` | [モデル実行](model-execution.md)で説明する、固定したプロバイダープロファイル |
| `evaluations` | 正確なプロファイルとタスクファミリーに対する、独立した署名付き `model_evaluation` エンベロープ |
| `availability` | 新鮮で、プロファイルに紐づいた運用上の観測 |

`--routing` がフェーズの対応表を提供するため、別の `--profiles` ファイルは任意です。両方を指定した場合、有効にするフェーズと外側のタイムアウトは `--profiles` が決定し、リゾルバーはモデル選択にルーティングファイルのフェーズ設定を使います。モデルを選択するたびに、リゾルバーは外部のルーティングファイルを再読み込みします。トップレベルのフェーズ対応表に新しいフェーズを追加した場合は、上限付きホスト呼び出しを再起動してください。

## 一つの段階で行える作業を限定する

フェーズは、実装やレビューなど、作業の一段階です。この例では、指定した二つのファイルに対して、実測に基づく費用・時間・品質条件の中でワーカーを動かします。パス、記録ID、プロファイル名を実際の値に置き換えてください。この断片だけでは、完全なルーティングファイルにはなりません。

```json
{
  "execution_kind": "model",
  "paths": ["src/feature.py", "tests/test_feature.py"],
  "record_ids": ["REQ-FEATURE"],
  "risk_profile": "standard",
  "stage": "local",
  "timeout_s": 120,
  "max_output_tokens": 2048,
  "max_source_bytes": 1048576,
  "instructions": "Implement the declared feature and run its existing acceptance check. Report actual changes and unresolved findings.",
  "model_request": {
    "task_class": "T2",
    "task_family": "small-code-change",
    "evaluation_suite_version": "small-code-change-v3",
    "allowed_profile_ids": ["pinned-local-worker", "pinned-api-worker"],
    "required_capabilities": ["code"],
    "data_policy": "private",
    "min_samples": 10,
    "min_acceptance_rate": 0.9,
    "max_contract_violation_rate": 0,
    "max_tool_failure_rate": 0.05,
    "max_cost": 1.5,
    "cost_unit": "USD",
    "max_latency_s": 120,
    "cost_per_second": 0.005,
    "tokenizer": "tiktoken:cl100k_base",
    "framing_reserve_tokens": 256
  }
}
```

具体的なリポジトリ相対のUTF-8ファイルパスを使用します。プロンプトには、作業の識別情報、受け入れ基準、適用される統治、範囲を限定したファイル内容、実際のソースダイジェストが含まれます。宣言した新規ファイルは、存在しないものとして表現します。このテキストアダプターは、ディレクトリの展開、シンボリックリンク、バイナリ入力、コンテキストの暗黙の切り詰めには対応しません。それらを扱う場合はタスクを分割するか、別途評価したハーネスを使ってください。`max_source_bytes` の既定値は1 MiBです。

リゾルバーは、設定されたトークナイザーでシリアライズ済みメッセージを数え、そのうえで出力とプロバイダーのフレーミング用の余裕を確保します。正確なカウントとは、そのトークナイザーとシリアライズされたテキストに対する値です。プロバイダーの総コンテキスト上限を前提にする前に、デプロイに適したトークナイザーとフレーミング予約量を選んでください。要求に `context_tokens` を指定した場合、それは追加の最小予約量であり、観測したカウントを減らす方法にはなりません。

ロールはフェーズが決定します。`implement` と `finding` はワーカー、`review` と `audit` は独立レビュアー、`investigate` はオーケストレーターを使います。モデル選択によって、実装者の実行主体がその独立レビュアーに変わることはできません。`completion` フェーズは、モデルのテキストをリリース権限として使えません。通常の決定的な `argv` フェーズはモデル選択を経由せず、引き続きホストの実行ポリシーに従います。

別にバージョン管理されたベンチマークコーパスを固定するには、`model_request` 内に `qualification_binding: {"target_id": "...", "revision": "...", "snapshot": "..."}` を指定します。指定しない場合、評価は現在の対象、コミット、ポリシースナップショットに紐づく必要があります。コーパスを再利用する場合も、正確なプロファイルダイジェスト、タスククラス、ファミリー、スイートのバージョン、鮮度、閾値を満たす必要があります。

## 実行で生成されるもの

選択したプロファイルの実行主体とプロファイルダイジェストは、実行認可、タスクファイル、永続実行結果に入ります。実行権限付与はホストが別途確認します。外部の選択バンドルはモード `0600` で保存され、SHA256によってホストタスクに紐づきます。署名鍵や権限者のディレクトリは含みません。有効期限は、選択したプロファイルの適格性または可用性の最も早い期限です。実行前に、実際の候補リビジョンとソースのバイト列を再確認します。

プロバイダーの応答が成功すると、タスクとstdout/stderrログの隣に `model-output.json` を作成します。返却テキスト、実際のプロファイル、試行したフォールバック、評価識別子、紐づけを記録します。ワーカーの成功は独立レビューをキューに追加します。レビューモデルが作業完了を主張しても `awaiting_evidence` のままであり、義務を満たせるのは、認証された独立した受け入れレシートだけです。

信頼済みレビュアーのラッパーや、人間による署名ワークフローを、実装主体から分離してください。通常のモデル出力に自動で署名することはありません。

トランスポートの具体的な用途は異なります。

| 作業 | 適切なハーネスと結果 |
| --- | --- |
| 数個のソースファイルを修正し、既存のテストを実行する | 適格性評価済みのコマンドエージェントと、明示的に範囲を限定したツールハーネスを使います。プロンプトをstdinで受け取り、チェックアウト内で作業します。 |
| 提供されたファイルを受け入れ基準に照らしてレビューする | 適格性評価済みのテキストAPIまたはコマンドプロファイルを使います。レビュー指摘は、独立した判定に使う成果物になります。 |
| 移行計画、文書、テストケース、パッチ案を作成する | 適格性評価済みのテキストAPIプロファイルを使います。出力成果物が納品物であり、認可された後続手順で適用・実行できます。 |
| APIが生成したパッチを適用し、ツールを繰り返し呼び出す | そのツールループを実装した評価済みのコマンドハーネスを使います。組み込みのテキストHTTPトランスポートは、パッチの適用やプロバイダーのツール呼び出しを実行しません。 |

範囲指定とプロンプトは、OSサンドボックスを構成しません。コマンドはホストのOS主体と、設定された環境変数の許可リストで実行します。敵対的なワーカーコードから信頼済みホストを保護するには、別のOSアカウント、コンテナ、または他の実行境界が必要です。組み込みアダプターが起動するプロセスは、ホストのプロセスグループ内に留まるため、外側のタイムアウトで入れ子のモデルプロセスも停止します。そのグループから意図的に抜け出すコマンドには、より強いOS境界が必要です。

## フォールバック、予算、継続

選択では、独立して受け入れられたタスク1件あたりの実測費用と、遅延、キュー待ちを比較します。これにより、1回の応答の名目価格だけでなく、受け入れ済みタスクの費用を通して手戻りも考慮します。`max_cost` は実測・見積費用に対する予算であり、プロバイダーの最終請求額を保証するものではありません。出力トークン、ローカルの実時間、応答バイト数には、明示的な実行上限があります。

自動フォールバックは、適格性が確認され、許可されたプロファイル集合の中に留まり、現在の実行主体を維持します。試みるのは、コマンドを起動できなかった場合か、HTTP 429によって要求を拒否された場合だけです。タイムアウト、コマンドの非ゼロ終了、HTTPサーバーエラー、通信結果不明、不正な応答では、重複実行を起動しません。各フォールバックは、残っている合計費用の見積予算に収まる必要があります。実行主体を変えるには、新しいホスト認可とクレームが必要です。

適格なプロファイルがない場合、永続項目は将来の起動時刻付きの `blocked_profile` になります。信頼済みホスト設定を通して評価または可用性を更新し、再びループを呼び出してください。義務は未完了のまま残ります。`probe_availability: true` を使うと、選択時に実行ファイルの存在またはAPIのモデル一覧を更新できます。

コマンドのプローブは、ログイン、モデルアクセス、GPUの余剰容量を証明しません。ホストは引き続き、実行主体の同時実行制限を原子的に強制します。同じリソースをほかのコントローラーも使う場合は、現在のキュー・容量の観測を提供してください。

[ローカルホストガイド](local-host.md)のとおり、上限付きのタイマー呼び出しと、別の読み取り専用監視を使用します。プロセスの停止、実行予算の経過、モデルの利用不能が、プロダクトの完了になることはありません。

## モデル認証情報なしで動かせる例

次の例は、実際のコマンドトランスポートを使ってスクリプト化したフィクスチャを実行し、独立した2つの一時作業領域で評価し、観測結果に署名したうえで、適格性を確認するホストを実行します。この評価が認めるのは、宣言されたタスクに対する試験用フィクスチャだけです。商用LLMやローカルLLMの品質を証明するものではありません。このPython APIの例は、[貢献ガイド](../../CONTRIBUTING.ja.md)に従って準備したXDGのチェックアウトで実行します。ターミナルはそのチェックアウトに置いたままにしてください。`uv run`が開発用の環境を使います。

```sh
export XDG_QUALIFIED_DEMO="$(mktemp -d)"
uv run --locked --extra dev python - <<'PY'
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from devgov.core import Registry, canonical
from devgov.models import run_evaluation
from devgov.policy import EvidenceAuthority
from devgov.project import initialize_project
from devgov.providers import probe_profile, run_profile

base = Path(os.environ["XDG_QUALIFIED_DEMO"])
candidate, state = base / "candidate", base / "host-state"
state.mkdir()
initialize_project(candidate, "qualified-demo", "Implement the ready flag",
    "src/feature.txt contains ready, checked independently",
    [sys.executable, "-c", "from pathlib import Path; assert Path('src/feature.txt').read_text() == 'ready\\n'"])
(candidate / "src").mkdir()
(candidate / "src/feature.txt").write_text("pending\n")
for argv in (["git", "init", "-q"], ["git", "add", "."],
             ["git", "-c", "user.name=XDG Demo", "-c", "user.email=demo@example.invalid", "commit", "-qm", "initial scope"]):
    subprocess.run(argv, cwd=candidate, check=True)
revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=candidate, text=True).strip()
registry = Registry(candidate)
authority = EvidenceAuthority.create(state / "trust", "qualified-demo", {
    "fixture-worker": {"roles": ["worker"], "targets": ["product"]},
    "fixture-evaluator": {"roles": ["independent_reviewer"], "targets": ["product"]}
}, candidate_root=candidate)
code = "import json,sys; from pathlib import Path; json.load(sys.stdin); Path('src/feature.txt').write_text('ready\\n'); print('changed ready flag')"
profile = {
    "id": "fixture-command-v1", "model_id": "scripted-fixture", "model_version": "fixture-v1",
    "harness_version": "inline-script-v1", "reasoning_effort": "none", "execution_channel": "cli",
    "actor": "fixture-worker", "roles": ["worker"], "task_classes": ["T3"],
    "capabilities": ["code"], "data_policies": ["private"], "context_tokens": 65536,
    "cost_per_call": 0, "max_output_tokens": 1024, "timeout_s": 5,
    "transport": {"type": "command", "argv": [sys.executable, "-c", code]}
}
suite = {
    "id": "fixture-suite-v1", "target_id": "product", "revision": revision, "snapshot": registry.snapshot,
    "task_class": "T3", "task_family": "ready-flag", "evaluation_suite_version": "v1",
    "evaluator_actor": "fixture-evaluator",
    "cases": [{"id": str(i), "request": {"messages": [{"role": "user", "content": "Implement the ready flag"}]}} for i in range(2)]
}
def runner(selected, request):
    with tempfile.TemporaryDirectory(dir=state) as directory:
        work = Path(directory)
        (work / "src").mkdir()
        (work / "src/feature.txt").write_text("pending\n")
        observation = run_profile(selected, request, cwd=work)
        observation["observed_ready_flag"] = (work / "src/feature.txt").read_text() == "ready\n"
        return observation
def oracle(case, observation):
    return {"accepted": observation.get("observed_ready_flag") is True,
            "contract_violation": False}
now = datetime.now(timezone.utc)
evaluation = run_evaluation(profile, suite, runner, oracle, now.isoformat(), (now + timedelta(hours=1)).isoformat())
envelope = authority.sign("fixture-evaluator", evaluation, now=now.isoformat(), ttl_s=3600)
phase = {
    "execution_kind": "model", "paths": ["src/feature.txt"], "record_ids": ["REQ-PROJECT"],
    "timeout_s": 10, "max_output_tokens": 512, "stage": "local", "risk_profile": "standard",
    "model_request": {"task_class": "T3", "task_family": "ready-flag", "evaluation_suite_version": "v1",
        "allowed_profile_ids": [profile["id"]], "required_capabilities": ["code"], "data_policy": "private",
        "min_samples": 2, "max_cost": 0, "max_latency_s": 10}
}
routing = {"schema_version": 1, "phases": {"implement": phase}, "profiles": [profile],
           "evaluations": [envelope], "availability": [probe_profile(profile)]}
policy = {
    "schema_version": 1, "project_id": "qualified-demo", "snapshot": registry.snapshot,
    "grants": [{"actor": "fixture-worker", "actions": ["execute"], "targets": ["product"],
        "paths": ["src/feature.txt"], "record_ids": ["REQ-PROJECT"], "stages": ["local"], "profiles": ["standard"]}],
    "profiles": {"standard": {"allow_deferred": []}}, "protected_paths": [],
    "required_gates": {"local": []}, "nonwaivable": [], "debt_budget": {"max_open": 0, "max_risk": 0}
}
for name, value in (("routing.json", routing), ("policy.json", policy)):
    (state / name).write_bytes(canonical(value) + b"\n")
print(base)
PY
uv run --locked --extra dev xdg --root "$XDG_QUALIFIED_DEMO/candidate" host init \
  --database "$XDG_QUALIFIED_DEMO/host-state/host.sqlite" \
  --trust-dir "$XDG_QUALIFIED_DEMO/host-state/trust" --implementer fixture-worker
uv run --locked --extra dev xdg --root "$XDG_QUALIFIED_DEMO/candidate" host run \
  --database "$XDG_QUALIFIED_DEMO/host-state/host.sqlite" \
  --trust-dir "$XDG_QUALIFIED_DEMO/host-state/trust" \
  --policy "$XDG_QUALIFIED_DEMO/host-state/policy.json" \
  --routing "$XDG_QUALIFIED_DEMO/host-state/routing.json" \
  --max-steps 1 --max-seconds 10
```

最後のJSONは、`executed_steps: 1`、`status: paused_budget`、`target.program_completion_authorized: false`を返します。この例は1ステップだけを許可するので、一時停止は想定どおりです。`src/feature.txt`には`ready`が入り、`target.dispatchable`にレビュー作業が残ります。

実装用の模擬処理が成功しても、独立した受け入れやリリース判断にはならないため、レビュー要件は残ります。同じデータベースに対して再度`host status`を実行すると、保存されたレビュー作業を確認できます。

実モデルには、フィクスチャのプロファイルを置き換え、適切な独立評価スイートを再実行してください。実際のモデル・デプロイのリビジョン、ハーネスのバージョン、推論量、実行チャネル、許可する環境、トランスポート設定を固定します。不変のプロバイダーID、または固定されたローカルの重み・量子化デプロイを優先してください。XDGは宣言されたプロファイルの識別情報と応答のモデルIDを確認しますが、リモートサーバー内部の重みや、運用者が管理する別名が変わらないことまでは証明できません。

プロファイルのフィールドが変わるとダイジェストが変わり、新しく一致する適格性評価が必要になります。プロファイルにハーネスのバージョンを記すだけでなく、ホスト自身のデプロイでもトランスポートコードのバージョンを固定してください。
