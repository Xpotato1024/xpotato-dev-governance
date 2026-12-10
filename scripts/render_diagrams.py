"""Render the reviewed EN/JA documentation diagrams using only the standard library.

Run with --check to compare generated SVG bytes without modifying tracked files.
The layer IDs, workload classes and role candidates come from the canonical
framework. The implementation diagram checks its named classes, constructor
connections and functions against Python ASTs. Its selected edges are a reviewed
explanation, not an automatically inferred complete call graph.
"""
import argparse
import ast
import hashlib
import html
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WIDTH = 720
FONT = "Noto Sans CJK JP, DejaVu Sans, sans-serif"


def esc(value):
    return html.escape(str(value), quote=True)


def pick(lang, en, ja):
    return ja if lang == "ja" else en


class Canvas:
    def __init__(self, height, title, description, sources):
        self.height = height
        self.parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{height}" viewBox="0 0 {WIDTH} {height}" role="img" aria-labelledby="title desc">',
            f'<title id="title">{esc(title)}</title>',
            f'<desc id="desc">{esc(description)}</desc>',
            '<metadata>' + esc(json.dumps(sources, ensure_ascii=False, sort_keys=True)) + '</metadata>',
            '<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z" fill="#252525"/></marker></defs>',
            f'<rect width="{WIDTH}" height="{height}" fill="white"/>',
            f'<g font-family="{FONT}" fill="#171717">',
        ]
        self.text(32, 48, title, size=31, weight="700")

    def text(self, x, y, lines, *, size=25, weight="400", anchor="start", gap=None):
        if isinstance(lines, str):
            lines = [lines]
        gap = gap or round(size * 1.42)
        for index, line in enumerate(lines):
            self.parts.append(f'<text x="{x}" y="{y + index * gap}" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}">{esc(line)}</text>')

    def box(self, x, y, w, h, title, lines=(), *, title_size=26, body_size=23, dashed=False):
        dash = ' stroke-dasharray="8 5"' if dashed else ""
        self.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="white" stroke="#252525" stroke-width="2.5"{dash}/>')
        self.text(x + 18, y + 38, title, size=title_size, weight="700")
        self.text(x + 18, y + 74, lines, size=body_size)

    def line(self, points, *, arrow=True, dashed=False):
        marker = ' marker-end="url(#arrow)"' if arrow else ""
        dash = ' stroke-dasharray="7 5"' if dashed else ""
        data = " ".join(f"{x},{y}" for x, y in points)
        self.parts.append(f'<polyline points="{data}" fill="none" stroke="#252525" stroke-width="2.5" stroke-linejoin="round"{marker}{dash}/>')

    def footer(self, lines):
        if isinstance(lines, str):
            lines = [lines]
        self.text(32, self.height - 26 - (len(lines) - 1) * 29, lines, size=21, gap=29)

    def render(self):
        return "\n".join(self.parts + ['</g>', '</svg>', ''])


def source_model():
    framework = json.loads((ROOT / "governance/framework.json").read_text())
    layers = framework["layers"]
    classes = framework["model_profiles"]["classes"]
    candidates = framework["model_profiles"]["role_class_candidates"]
    assert [row["id"] for row in layers] == [f"L{n}" for n in range(6)]
    assert {row["id"] for row in classes} == {"D0", "T0", "T1", "T2", "T3"}
    assert next(row for row in classes if row["id"] == "D0")["kind"] == "machine"
    names = {"core": ["Registry"], "host": ["LocalHost"],
             "policy": ["PolicyEngine", "EvidenceAuthority"],
             "execution": ["QualifiedProfileResolver"], "mcp": ["Server"]}
    expected_attrs = {"LocalHost": {"registry", "verify_receipt", "authorize_action", "profile_resolver"},
                      "PolicyEngine": {"authority", "policy"},
                      "QualifiedProfileResolver": {"registry", "authority"}}
    checked = {}
    for module, required in names.items():
        tree = ast.parse((ROOT / "devgov" / f"{module}.py").read_text())
        actual = {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)}
        for name in required:
            assert name in actual, f"Diagram class missing: {module}.{name}"
            assert not actual[name].bases, f"Review new inheritance before drawing: {name}"
            if name in expected_attrs:
                attrs = {node.attr for node in ast.walk(actual[name])
                         if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                         and node.value.id == "self"}
                assert expected_attrs[name] <= attrs, f"Review changed connections: {name}"
            if name == "LocalHost":
                assert any(isinstance(node, ast.FunctionDef) and node.name == "run_once"
                           for node in actual[name].body), "Review changed host execution entry"
            checked[f"{module}.{name}"] = {"bases": []}
    for module, name in [("execution", "execute_selected"), ("providers", "run_profile")]:
        tree = ast.parse((ROOT / "devgov" / f"{module}.py").read_text())
        assert any(isinstance(node, ast.FunctionDef) and node.name == name for node in tree.body)
        checked[f"{module}.{name}"] = {"kind": "function"}
    return {"framework": framework, "layers": layers, "classes": classes,
            "candidates": candidates, "implementation": checked}


def provenance(model, keys):
    values = {key: model[key] for key in keys}
    digest = hashlib.sha256(json.dumps(values, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return {"generator": "scripts/render_diagrams.py", "source_fields": keys,
            "source_digest": digest, "source": "governance/framework.json; named devgov modules"}


def development_loop(lang, model):
    title = pick(lang, "How does work move forward?", "開発は、どう進む？")
    description = pick(lang,
        "Define the goal, implement, run mechanical checks, obtain independent review, then authorize delivery. Failed checks or review return work to diagnosis and the causal stage; a worker exit is not completion.",
        "要件を決め、実装し、機械検証と独立したレビューを経て、権限を確認して公開します。検証やレビューの不合格は原因を調べて該当する段階へ戻します。ワーカーの終了だけでは完了しません。")
    c = Canvas(1000, title, description, provenance(model, ["layers"]))
    c.text(32, 88, pick(lang, "Progress requires both results and permission.", "成果の確認と、操作の許可を別々に扱います。"), size=23)
    steps = [
        (pick(lang, "1  Define the goal", "1  要件を決める"), pick(lang, ["State what must work", "and how it will be checked."], ["必要な動作と、その確かめ方を", "先に決める。"])),
        (pick(lang, "2  Implement", "2  実装する"), pick(lang, ["Work within the approved scope.", "Keep changes and results."], ["許可された範囲で変更し、", "変更内容と結果を残す。"])),
        (pick(lang, "3  Run checks", "3  機械で検証する"), pick(lang, ["Run the declared commands.", "A passing check is evidence."], ["決めたコマンドを実行する。", "成功は判断材料の一つ。"])),
        (pick(lang, "4  Review independently", "4  独立してレビューする"), pick(lang, ["Another identity checks the goal,", "missing work and actual use."], ["別の主体が要件、未実装、", "実際の利用を確かめる。"])),
        (pick(lang, "5  Authorize delivery", "5  権限を確認して公開する"), pick(lang, ["An independent release decision", "precedes merge or deployment."], ["独立したリリース判断を経て、", "マージやデプロイを行う。"])),
    ]
    ys = [120, 280, 440, 600, 760]
    for index, ((heading, body), y) in enumerate(zip(steps, ys)):
        c.box(32, y, 454, 132, heading, body, title_size=25, body_size=23)
        if index < 4:
            c.line([(259, y + 132), (259, ys[index + 1] - 4)])
    c.box(510, 390, 178, 218, pick(lang, "Rework", "差し戻し"),
          pick(lang, ["Find the cause.", "Return to its", "stage; do not", "hide the failure."],
               ["原因を調べる。", "該当する段階", "へ戻し、", "修正する。"]), title_size=24, body_size=21)
    c.line([(486, 490), (506, 490)])
    c.line([(486, 660), (599, 660), (599, 612)])
    c.line([(599, 390), (599, 186), (490, 186)], dashed=True)
    c.line([(599, 346), (490, 346)], dashed=True)
    c.footer(pick(lang, ["Passing tests or ending a worker session is not release approval.", "The return path depends on the diagnosed cause."],
                  ["テスト成功やワーカーの終了だけでは、公開を許可しません。", "戻す段階は、発見した場所ではなく原因で決めます。 "]))
    return c.render()


def layers(lang, model):
    title = pick(lang, "Where should a failure be fixed?", "問題は、どの段階で直す？")
    c = Canvas(1120, title, pick(lang,
        "Six responsibility layers separate goals, specification, development policy, execution, independent verification and delivery. Execution has AI work L3A and deterministic work L3B. Diagnose the cause instead of always retrying the worker.",
        "目的、仕様、開発ルール、実行、独立検証、公開運用を六つの責任層に分けます。実行はAIのL3Aと決定的処理のL3Bに分かれます。原因の層を調べ、ワーカーへの再試行だけで済ませません。"), provenance(model, ["layers"]))
    c.text(32, 88, pick(lang, "Layers describe responsibility, not model strength.", "レイヤーは責任の区分です。モデル性能の順位ではありません。"), size=23)
    labels = {
        "L0": ("Goals and delegation", "目的と委任", "What matters; which decisions stay human.", "何を目指し、どこまで任せるか。"),
        "L1": ("Specification", "仕様", "Required behavior and acceptance conditions.", "必要な動作と、受け入れる条件。"),
        "L2": ("Development rules", "開発のルール", "Checks, permissions, budgets and deferrals.", "検証、権限、予算、許容する未完了。"),
        "L4": ("Independent verification", "独立した検証", "Check actual evidence and missing work.", "実際の証拠と、残る不足を確かめる。"),
        "L5": ("Delivery and operation", "公開と運用", "Merge, deploy, observe and recover.", "マージ、配備、監視、復旧。"),
    }
    positions = {"L0": 120, "L1": 246, "L2": 372, "L3": 498, "L4": 694, "L5": 820}
    for layer in model["layers"]:
        key = layer["id"]; y = positions[key]
        if key != "L3":
            en, ja, en_body, ja_body = labels[key]
            c.box(32, y, 590, 104, key + "  " + pick(lang, en, ja), pick(lang, en_body, ja_body), title_size=26, body_size=22)
        else:
            c.box(32, y, 590, 174, pick(lang, "L3  Execution", "L3  実行"), ())
            c.line([(327, y + 55), (327, y + 153)], arrow=False)
            c.text(50, y + 86, pick(lang, "L3A  AI work", "L3A  AIによる作業"), size=24, weight="700")
            c.text(50, y + 122, pick(lang, ["Design and implement", "within the task scope."], ["範囲を決めて、", "設計・実装する。"]), size=22)
            c.text(346, y + 86, pick(lang, "L3B  Deterministic", "L3B  決定的な処理"), size=24, weight="700")
            c.text(346, y + 122, pick(lang, ["Run known algorithms", "and commands."], ["既知の手順や", "コマンドを実行する。"]), size=22)
    c.line([(622, 746), (664, 746), (664, 298), (626, 298)], dashed=True)
    c.text(32, 970, pick(lang, "A failed test can reveal a specification error (L1).", "テストで見つかった問題でも、原因が仕様ならL1へ戻します。"), size=23)
    c.footer(pick(lang, ["Examples: code defect → L3A; runner failure → L3B;", "wrong check/oracle → L4. Confirm the cause before changing it."],
                  ["例：実装の誤り→L3A、実行環境の故障→L3B、", "判定基準の誤り→L4。原因を確かめてから変更します。 "]))
    return c.render()


def roles_and_classes(lang, model):
    title = pick(lang, "Role and workload are separate", "担当する役割と、作業の難しさは別")
    c = Canvas(950, title, pick(lang,
        "A candidate assignment matrix separates workload classes T0 through T3 from worker, orchestrator and independent reviewer roles. D0 is deterministic machinery, outside the model classes. Candidate membership grants neither qualification nor permission.",
        "T0からT3の作業クラスと、実装、調整、独立レビューの役割を別軸の表で示します。D0はモデルではなく決定的な処理です。候補に含まれるだけでは、適格性も実行権限も得られません。"), provenance(model, ["classes", "candidates"]))
    c.text(32, 90, pick(lang, "Candidate roles — not measured qualifications", "役割への割り当て候補。適格性を測定した結果ではありません。"), size=22)
    cols = ["worker", "orchestrator", "independent_reviewer"]
    labels = pick(lang, ["Worker", "Coordinator", "Reviewer"], ["実装", "調整", "独立確認"])
    c.text(48, 152, pick(lang, "Workload class", "作業クラス"), size=25, weight="700")
    xs = [382, 505, 628]
    for x, label in zip(xs, labels):
        c.text(x, 152, label, size=22, weight="700", anchor="middle")
    c.line([(32, 176), (688, 176)], arrow=False)
    descriptions = {
        "T0": ("Deep design / diagnosis", "難しい設計・原因の診断"),
        "T1": ("Complex implementation", "複雑な実装・調整"),
        "T2": ("Bounded implementation", "範囲を限定した実装"),
        "T3": ("Constrained repeated work", "指示が明確な反復作業"),
    }
    for index, key in enumerate(["T0", "T1", "T2", "T3"]):
        y = 211 + index * 108
        c.text(48, y, key, size=28, weight="700")
        c.text(48, y + 35, pick(lang, *descriptions[key]), size=22)
        for x, role in zip(xs, cols):
            c.text(x, y + 18, "○" if key in model["candidates"][role] else "—", size=32, anchor="middle")
        c.line([(32, y + 64), (688, y + 64)], arrow=False)
    c.text(32, 658, pick(lang, "○ Candidate     — Not in this default candidate set", "○ 候補に含む　　— この既定の候補には含めない"), size=22)
    c.box(32, 694, 656, 108, pick(lang, "D0  Deterministic tools, not an LLM", "D0  モデルを使わない決定的な処理"),
          pick(lang, "Runner, policy checks and reconciliation use D0.", "実行係、ポリシー判定、状態の照合はD0が担当します。"), title_size=25, body_size=22)
    c.footer(pick(lang, ["Select an exact model + harness using task-specific evidence.", "A class never grants authority. A worker cannot approve itself."],
                  ["実際のモデルと実行環境を、タスク別の証拠で選びます。", "クラスは権限を与えません。実装者は自分を承認できません。 "]))
    return c.render()


def completion(lang, model):
    title = pick(lang, "What permits target completion?", "何がそろえば、完了にできる？")
    c = Canvas(1180, title, pick(lang,
        "Completion requires accepted mandatory criteria, required audit coverage, no blocking or unhandled findings, and current authenticated evidence. An independent release decision is still required. Missing or stale evidence leaves durable pending work.",
        "必須基準の受け入れ、必要な監査、阻害する問題や未処置の発見がないこと、現在のソースに対応した認証済み証拠が必要です。さらに独立したリリース判断を要します。不足や古い証拠があれば未完了の作業を保持します。"), provenance(model, ["layers"]))
    c.text(32, 90, pick(lang, "Check the target as a whole, not just one task.", "一つのタスクではなく、目標全体について確認します。"), size=23)
    cards = [
        (pick(lang, "Required criteria", "必須の基準"), pick(lang, ["All required behavior", "has accepted evidence."], ["必要な動作すべてに、", "受け入れた証拠がある。"])),
        (pick(lang, "Required audits", "必要な監査"), pick(lang, ["The declared scope", "has been reviewed."], ["決めた確認範囲を", "監査できている。"])),
        (pick(lang, "Findings handled", "発見した問題の処置"), pick(lang, ["No blockers or", "undisposed findings."], ["阻害問題や、処置が", "未定の発見がない。"])),
        (pick(lang, "Current evidence", "現在のソースの証拠"), pick(lang, ["Authenticated; matches", "source and policy."], ["認証済みで、現在の", "ソースと方針に一致。"])),
    ]
    for index, (heading, body) in enumerate(cards):
        x = 32 + (index % 2) * 344; y = 126 + (index // 2) * 166
        c.box(x, y, 312, 142, heading, body, title_size=24, body_size=23)
    c.line([(188, 268), (188, 280), (16, 280), (16, 468), (360, 468)], arrow=False)
    c.line([(532, 268), (532, 280), (704, 280), (704, 468), (360, 468)], arrow=False)
    c.line([(188, 434), (188, 468), (360, 468), (360, 504)])
    c.line([(532, 434), (532, 468), (360, 468)], arrow=False)
    c.box(134, 510, 452, 108, pick(lang, "All conditions hold?", "すべての条件がそろったか？"),
          pick(lang, "The controller checks the recorded evidence.", "コントローラーが、保存した証拠を照合する。"), title_size=26, body_size=20)
    c.line([(360, 618), (360, 692)])
    c.text(380, 662, pick(lang, "Yes", "はい"), size=23)
    c.box(134, 698, 452, 122, pick(lang, "Independent release decision", "独立したリリース判断"),
          pick(lang, ["A separately authorized identity", "accepts this exact observed state."], ["別の権限主体が、この状態に", "対する受け入れを決める。"]), title_size=24, body_size=22)
    c.line([(360, 820), (360, 872)])
    c.box(134, 878, 452, 80, pick(lang, "Completion is authorized", "完了を許可できる"), (), title_size=25)
    c.box(134, 978, 452, 80, pick(lang, "Keep the target open", "未完了の作業を保持する"), (), title_size=25, dashed=True)
    c.line([(586, 562), (666, 562), (666, 1018), (590, 1018)], dashed=True)
    c.text(619, 539, pick(lang, "No", "いいえ"), size=22)
    c.footer(pick(lang, ["If anything is missing: keep the target open and retain next work.", "Optional deferrals need valid authorization and a review deadline."],
                  ["不足があれば未完了のまま、次に必要な作業を保持します。", "任意項目の延期にも、有効な許可と見直し期限が必要です。 "]))
    return c.render()


def dependencies(lang, model):
    title = pick(lang, "How are the Python parts connected?", "Pythonの実装は、どうつながる？")
    c = Canvas(1624, title, pick(lang,
        "CLI and MCP assemble objects. LocalHost uses Registry and policy/receipt callbacks. PolicyEngine uses EvidenceAuthority. Optional QualifiedProfileResolver uses Registry and EvidenceAuthority to select a model and returns the selected profile to LocalHost.run_once. That host method starts a separate process for execution.execute_selected, which calls providers.run_profile. These are object use, callback and input-passing relationships, not class inheritance.",
        "CLIとMCPが必要なオブジェクトを組み立てます。LocalHostはRegistryと認可・証拠検証のコールバックを使います。PolicyEngineはEvidenceAuthorityを使います。任意のQualifiedProfileResolverもRegistryとEvidenceAuthorityを使って選択し、結果をLocalHost.run_onceに返します。そのホストメソッドが別プロセスを起動し、execute_selectedからrun_profileを呼びます。継承ではなく、利用・コールバック・入力の受け渡しの関係です。"), provenance(model, ["implementation"]))
    c.text(32, 90, pick(lang, "Arrows show use or wiring; none is an inheritance arrow.", "矢印は利用・接続を表します。クラスの継承図ではありません。"), size=22)
    c.box(32, 120, 656, 98, "CLI / MCP", pick(lang, "Entry points assemble the required objects and callbacks.", "入口で、必要なオブジェクトとコールバックを組み立てる。"), title_size=28, body_size=22)
    c.line([(360, 218), (360, 262)])
    c.box(32, 268, 656, 130, "LocalHost", pick(lang, ["Keeps work in SQLite and runs authorized steps.", "Policy and receipt verification are supplied as callbacks."], ["SQLiteに作業を保持し、許可された処理を実行する。", "認可と証拠検証は、外から渡された関数を呼ぶ。"]), title_size=28, body_size=23)
    c.line([(188, 398), (188, 450)])
    c.line([(532, 398), (532, 450)], dashed=True)
    c.box(32, 456, 312, 130, "Registry", pick(lang, ["Loads contracts, scope", "and current policy data."], ["契約、作業範囲、", "現在の方針を読み込む。"]), title_size=27, body_size=22)
    c.box(376, 456, 312, 130, "PolicyEngine", pick(lang, ["Evaluates grants", "and required evidence."], ["操作権限と、必要な", "証拠を判定する。"]), title_size=26, body_size=22)
    c.line([(532, 586), (532, 640)])
    c.box(376, 646, 312, 130, "EvidenceAuthority", pick(lang, ["Signs and verifies", "principal-bound receipts."], ["権限主体に結び付いた", "証拠を署名・検証する。"]), title_size=23, body_size=22)
    c.line([(688, 334), (706, 334), (706, 714), (692, 714)], dashed=True)
    c.text(32, 666, pick(lang, ["Solid: use / call", "Dashed: supplied", "callback or input"], ["実線：利用・呼び出し", "破線：外から渡す関数", "または入力の受け渡し"]), size=23)
    c.line([(32, 334), (14, 334), (14, 860), (28, 860)], dashed=True)
    c.box(32, 818, 656, 146, "QualifiedProfileResolver", pick(lang, ["Optional: selects a qualified model for the task.", "It also uses Registry and EvidenceAuthority.", "Deterministic command profiles skip this selector."], ["任意：タスクに適格なモデルを選ぶ。", "RegistryとEvidenceAuthorityも利用する。", "決定的なコマンド実行では、この選択を省略できる。"]), title_size=27, body_size=22, dashed=True)
    c.line([(360, 964), (360, 1022)], dashed=True)
    c.text(382, 1003, pick(lang, "Selected profile", "選択結果を返す"), size=22)
    c.box(32, 1028, 656, 112, "LocalHost.run_once()", pick(lang, ["The same host receives the selected profile", "and starts a separate process."], ["同じホストが選択結果を受け取り、", "別プロセスを起動する。"]), title_size=26, body_size=23)
    c.line([(360, 1140), (360, 1196)])
    c.text(382, 1179, pick(lang, "Starts process", "プロセスを起動"), size=22)
    c.box(32, 1202, 656, 118, "execution.execute_selected()", pick(lang, ["Runs in that process using the selected model profile.", "Checks the selection and task binding before execution."], ["そのプロセス内で、選択したモデル設定を使う。", "実行前に、選択結果と作業の対応を確認する。"]), title_size=26, body_size=22)
    c.line([(360, 1320), (360, 1372)])
    c.box(32, 1378, 656, 116, "providers.run_profile()", pick(lang, ["Function that runs the command or sends an HTTP request.", "It does not grant acceptance or release authority."], ["コマンドまたはHTTPリクエストを実行する関数。", "受け入れや公開の権限は与えない。"]), title_size=26, body_size=22)
    c.footer(pick(lang, ["Selected connections. Names match the implementation.", "The reusable rules and the optional local host remain separate."],
                  ["主要な接続を抜粋。クラス・関数名は実装と同じです。", "再利用するルールと、任意のローカル実行機能を分けています。 "]))
    return c.render()


RENDERERS = {
    "development-loop": development_loop,
    "layers": layers,
    "roles-and-classes": roles_and_classes,
    "completion": completion,
    "dependencies": dependencies,
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare only; do not modify files")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "docs/images")
    args = parser.parse_args()
    model = source_model()
    changed = []
    files = []
    for name, renderer in RENDERERS.items():
        for lang in ("en", "ja"):
            path = args.output_dir / f"{name}-{lang}.svg"
            data = renderer(lang, model).encode("utf-8")
            if not path.is_file() or path.read_bytes() != data:
                changed.append(path.name)
                if not args.check:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(data)
            files.append(path.name)
    print(json.dumps({"status": "failed" if args.check and changed else "pass",
                      "mode": "check" if args.check else "render", "files": files,
                      "different_files": changed}, ensure_ascii=False))
    return 1 if args.check and changed else 0


if __name__ == "__main__":
    raise SystemExit(main())
