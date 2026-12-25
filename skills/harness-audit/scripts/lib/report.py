"""result.json から、採点表の骨組み（report-draft.md）を作る。点は空欄のまま残す。"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[2] / "assets" / "report-template.md"
# 並びは references/20-concerns/00-index.md の分類の順（基盤 → 設計 → 品質 → 運用）
CONCERN_LABEL = {
    "harness-core": "基盤：規則台帳・完了の定義", "claude-code-config": "基盤：Claude Code の設定",
    "tech-stack": "設計：使用技術・バージョン", "structure": "設計：フォルダ構成・命名",
    "architecture": "設計：層の依存・モジュール境界", "system-spec": "設計：システム仕様",
    "code-quality": "品質：コーディング規約・静的解析", "testing": "品質：テスト方針",
    "docs-sync": "品質：仕様書・文書の同期", "change-workflow": "品質：変更の仕様・ブランチ・コミット・PR",
    "security-ops": "運用：秘密情報・権限・本番反映", "api-slo": "運用：API 制約・SLO",
    "availability": "運用：可用性・復旧",
}
CONCERN_ORDER = {cid: i for i, cid in enumerate(CONCERN_LABEL)}
STAGES = ["define", "start", "deliver", "enforce", "measure"]


def _rows(result: dict) -> str:
    rows = []
    for pid, st in result["stacks"].items():
        if not st.get("detected"):
            continue
        concerns: dict[str, dict] = {}
        for ex in st.get("expects", []):
            c = concerns.setdefault(ex["concern"], {s: [] for s in STAGES})
            c[ex["stage"]].append("－" if ex.get("not_applicable") else ("●" if ex["found"] else "○"))
        for n in st.get("nfr", []):
            c = concerns.setdefault(n["concern"], {s: [] for s in STAGES})
            c["define"].append("●" if n["spec_hits"] else "○")
            c["measure"].append("●" if n["code_hits"] else "○")
        for cid, stages in sorted(concerns.items(), key=lambda kv: CONCERN_ORDER.get(kv[0], len(CONCERN_ORDER))):
            cells = []
            for s in STAGES:
                marks = "".join(stages[s])
                cells.append(f"（手がかり {marks}）" if marks else "")
            low = "（検出の確度：低）" if st.get("confidence") == "low" else ""
            rows.append(f"| {st['name']}{low} × {CONCERN_LABEL.get(cid, cid)} | " + " | ".join(cells) + " | |")
    for lang in result.get("unpacked_languages", []):
        rows.append(f"| {lang}（パックなし。行を手作業で作る） | | | | | | |")
    return "\n".join(rows)


def _summary(r: dict, max_list: int) -> str:
    d, c, e = r["delivery"], r["clarity"], r["enforcement"]
    lines = []
    al = d["always_loaded"]
    lines.append(f"- 常に読み込まれる文書：{len(al['files'])} 件・合計 {al['total_lines']} 行（予算 {al['budget']} 行）")
    if d.get("agents_md_direct"):
        lines.append("- CLAUDE.md が無く、AGENTS.md が直接読み込まれる（Claude Code v2.1.277 以降の既定。古い CLI では読まれない）")
    else:
        lines.append(f"- AGENTS.md を CLAUDE.md から読み込んでいるか：{'はい' if d['agents_md_imported'] else 'いいえ'}")
    over = [b for b in d["budgets"] if b.get("level") != "near"]
    near = [b for b in d["budgets"] if b.get("level") == "near"]
    lines.append(f"- 行数の目安を超えた文書：{len(over)} 件・目安の 2 割以内の超過 {len(near)} 件")
    ao = d.get("agents_md_not_loaded_by_claude", [])
    if ao:
        lines.append(f"- Claude Code が読み込まない AGENTS.md：{len(ao)} 件 {ao[:max_list]}"
                     "（同じフォルダか祖先に CLAUDE.md があり、`@AGENTS.md` で読み込んでいない）")
    hs = d["hops_summary"]
    lines.append(f"- 規則の本文：{hs['rule_docs_total']} 件。どこからも読まれない {len(hs['rule_docs_unreachable'])} 件・"
                 f"リンクを {hs['max_hops_budget']} 回より多くたどる {len(hs['rule_docs_far'])} 件")
    dead = [x["path"] for x in d["rules_paths"] if x["dead"]]
    lines.append(f"- `paths:` が 1 つのファイルにも一致しない rules：{len(dead)} 件 {dead[:max_list]}")
    lines.append(f"- リンク切れ・読み込み先が無い import：{len(d['broken_links'])} 件")
    lines.append(f"- 曖昧な語が多い文書（100 行あたり）：" +
                 ", ".join(f"{a['path']}（{a['per_100_lines']}）" for a in c["ambiguous"][:5]))
    ri = c["rule_ids"]
    lines.append(f"- 規則 ID：{ri['total']} 種類・定義の形 {ri['defined']}・必須の印 {len(ri['must'])}・"
                 f"複数ファイルで定義 {len(ri['multi_defined'])}")
    g = e["gates"]
    lines.append(f"- ゲート：{g['total']} 件。テストからだけ参照 {len(g['referenced_via_tests_only'])} 件・"
                 f"どこからも参照されていない {len(g['unreferenced'])} 件 {g['unreferenced'][:max_list]}")
    dc = e.get("done_command", {})
    cmds = [f"`{c['cmd']}`（定義 {'あり' if c['target_defined'] else ('不明' if c['target_defined'] is None else 'なし')}・"
            f"CI {'あり' if c['in_ci'] else 'なし'}）" for c in dc.get("from_entry_docs", [])[:8]]
    lines.append(f"- エントリーポイントの文書が指示するコマンド：{', '.join(cmds) or 'なし'}")
    gt = dc.get("gate_like_targets", {})
    lines.append("- 検査らしいタスクのターゲット：" + ("; ".join(f"{f}: {', '.join(ts[:8])}" for f, ts in gt.items()) or "なし"))
    fm = e["fix_messages"]
    lines.append(f"- 失敗メッセージに直し方の語があるゲート：{fm['with_fix_words']} / {fm['gates']}")
    ci = e["ci"]
    lines.append(f"- CI の定義：{', '.join(ci['definitions']) or 'なし'}。リモート：{', '.join(ci['remote_hosts']) or 'なし'}。"
                 f"不整合：{'; '.join(ci['platform_mismatch']) or 'なし'}")
    gh = e["git_hooks"]
    lines.append(f"- git hooks：定義 {gh['defined'] or 'なし'}・この手元でのインストール {gh['installed'] or '－'}")
    if gh.get("pre_commit_installed_types"):
        lines.append(f"- pre-commit の種類ごとのインストール：{gh['pre_commit_installed_types']}")
    if gh.get("pre_commit_stages_not_installed_by_default"):
        lines.append("- stages にあるが default_install_hook_types に無い種類（`pre-commit install -t` を別に実行しないと動かない）："
                     f"{gh['pre_commit_stages_not_installed_by_default']}")
    cs = e["claude_settings"]
    blocked = {True: "無効", False: "有効", None: "不明"}[cs["hooks_blocked"]]
    lines.append(f"- Claude Code の hooks：{len(cs['hooks'])} 件（この環境では {blocked}。根拠：{cs['hooks_blocked_basis']}）。"
                 f"hooks の外でも実行されないもの {len(cs['hook_only'])} 件。deny {cs['deny_count']} 件")
    mc = e["must_coverage"]
    lines.append(f"- 必須の規則のうちゲートで ID が参照されているもの：{mc['with_gate_reference']} / {mc['must_total']}（推定）")
    p = r.get("pitfalls") or {}
    if p:
        ru = p.get("rules_uncovered", [])
        lines.append("- paths 付きの規則がどれも当てはまらないファイル（手順 3 の候補）：" +
                     ("; ".join(f"{x['ext']} {x['uncovered']}/{x['files']} 件 {x['examples'][:max_list]}" for x in ru) or "なし"))
        dg = p.get("deny_gaps", {})
        if dg.get("pairs"):
            lines.append("- deny で片方だけ止めている操作：" +
                         "; ".join(f"`{x['denied']}` は止めるが {x['not_denied']} は止めない" for x in dg["pairs"]))
        if dg.get("powershell_forced") and dg.get("powershell"):
            lines.append(f"- PowerShell ツール：{dg['powershell']}")
        lf = p.get("lockfile_flags", [])
        lines.append(f"- lock ファイルを守らせない依存の導入：{len(lf)} 件 " +
                     str([f"{x['file']}:{x['line']}" for x in lf[:max_list]]))
        ca = p.get("ci_actions", {})
        if ca.get("workflows"):
            lines.append(f"- GitHub Actions：コミット SHA で固定していない uses {ca['unpinned_count']} 件・"
                         f"トップに permissions の無いワークフロー {len(ca['no_top_level_permissions'])} 件・"
                         f"timeout-minutes の無いジョブ {ca.get('jobs_without_timeout_count', len(ca['jobs_without_timeout']))} 件・"
                         f"pull_request_target {len(ca['pull_request_target'])} 件")
        if p.get("mcp_unpinned"):
            lines.append("- .mcp.json の注意：" + "; ".join(f"{x['server']}（{x['why']}）" for x in p["mcp_unpinned"][:max_list]))
        if p.get("secret_allowlist"):
            lines.append("- 秘密情報のスキャンから外している指定：" +
                         ", ".join(f"{x['file']}:{x['line']} `{x['path']}`" for x in p["secret_allowlist"][:max_list]))
    x = r.get("complexity") or {}
    if x:
        lines.append(f"- 規則の文の数（箇条書きの項目と表の行）：常に読み込まれる文書で {x['always_loaded_statements']}"
                     f"（目安 {x['always_loaded_budget']}{'、超過' if x['over_budget'] else ''}）・"
                     f"ハーネスの文書 {x['docs']} 本の合計 {x['statements_total']}")
        if x.get("exception_heavy"):
            lines.append("- 例外や条件の多い文書（規則の 5 つに 1 つ以上が「ただし」「を除き」など）：" +
                         ", ".join(f"{d['path']}（{d['exceptions']}/{d['statements']}）" for d in x["exception_heavy"][:max_list]))
        if x.get("deep_nesting"):
            lines.append("- 箇条書きが 4 段以上の文書：" + ", ".join(d["path"] for d in x["deep_nesting"][:max_list]))
        ed = x.get("exact_duplicates", [])
        if ed:
            lines.append(f"- 同じ文が複数のファイルにあるもの：{len(ed)} 件 " +
                         str([f"{g['count']} か所（{g['where'][0]} ほか）" for g in ed[:max_list]]))
        nd = x.get("near_duplicates", [])
        cross = [d for d in nd if not d["same_file"]]
        lines.append(f"- 言い回しが似た規則の組（重複・食い違いの候補）：{len(nd)} 組（うち別のファイル {len(cross)} 組）" +
                     (" " + str([f"{d['a']} ≒ {d['b']}" for d in nd[:max_list]]) if nd else ""))
        if x.get("stale_refs"):
            lines.append(f"- 文書が指すのにリポジトリに無いファイル・フォルダ：{len(x['stale_refs'])} 件 " +
                         str([f"{s['path']}:{s['line']} `{s['ref']}`" for s in x["stale_refs"][:max_list]]))
        if x.get("dead_rule_paths"):
            lines.append("- paths の glob がどのファイルにも当てはまらない規則：" +
                         ", ".join(f"{d['path']} {d['paths']}{'（読み込まれない）' if d['all_dead'] else ''}"
                                   for d in x["dead_rule_paths"]))
    n = r["measure"]["nfr"]
    lines.append(f"- 非機能要件の記述：{n['spec_mentions_total']} 行（数値と単位があるものの割合 {n['measurable_ratio']}）")
    lines.append("- 非機能要件のコード上の形跡：" +
                 ", ".join(f"{k} {len(v)}" for k, v in n["code_evidence"].items()))
    det = [f"{s['name']}（{s.get('detect_count', '-')} 件）" for s in r["stacks"].values() if s.get("detected")]
    lines.append(f"- 検出したスタック：{', '.join(det)}")
    lines.append(f"- 見つかった言語：{', '.join(r.get('languages', {}))}。パックの無いもの：{', '.join(r.get('unpacked_languages', [])) or 'なし'}")
    lines.append(f"- 目的の指定：{', '.join(r.get('purposes') or []) or 'なし（目的に合わない期待も ○ で出る。目的を判定して --purpose で指定すると N/A になる）'}")
    return "\n".join(lines)


def _docs_to_check(r: dict) -> str:
    """セッションが読み込む文書の一覧。手順 3 の 1 で、全部を開いてコードと照らす。

    評価の試行で、子フォルダの CLAUDE.md を開かずに終え、その中の誤りを 4 つ見落とした。
    """
    inv = r.get("inventory") or {}
    e = inv.get("entry") or {}
    groups = [
        ("エントリーポイント", [x["path"] for x in e.get("root", [])]),
        ("子フォルダの CLAUDE.md・AGENTS.md", [x["path"] for x in e.get("nested_claude_md", []) + e.get("nested_agents_md", [])]),
        ("規則ファイル", [x["path"] for x in inv.get("claude_rules", [])]),
        ("skills・サブエージェント・コマンド", [x["path"] for x in inv.get("skills", []) + inv.get("agents", [])
                                         + inv.get("commands", [])]),
    ]
    lines = []
    for label, paths in groups:
        for p in paths[:30]:
            lines.append(f"- [ ] {label}：`{p}`")
        if len(paths) > 30:
            lines.append(f"- [ ] {label}：ほか {len(paths) - 30} 件（`--print inventory` で一覧）")
    if not lines:
        return ""
    return ("読み込まれる文書（手順 3 の 1）。1 つずつ開き、確かめられる記述をコードと照らしたら印を付ける。"
            "開かなかった文書は、理由を付録に書く。この一覧も報告を出す前に消す。\n\n" + "\n".join(lines) + "\n\n")


def _candidates(r: dict, max_list: int) -> str:
    """pitfalls と complexity のうち、場所が分かる候補を「確かめた欠陥」の節の先頭に並べる。

    付録 C の要約にあるだけだと、報告を書くセッションが開かずに終わることが多かった。
    """
    items = []
    p = r.get("pitfalls") or {}
    for x in (p.get("deny_gaps") or {}).get("pairs", [])[:max_list]:
        nd = x["not_denied"] if isinstance(x["not_denied"], list) else [x["not_denied"]]
        items.append(f"deny で片方だけ止めている：`{x['denied']}` は止めるが " +
                     "・".join(f"`{n}`" for n in nd) + " は止めない")
    if (p.get("deny_gaps") or {}).get("powershell"):
        items.append(f"PowerShell ツール：{p['deny_gaps']['powershell']}")
    for x in p.get("lockfile_flags", [])[:max_list]:
        items.append(f"lock ファイルを守らせない依存の導入：`{x['file']}:{x['line']}`")
    ca = p.get("ci_actions") or {}
    if ca.get("unpinned_count"):
        items.append(f"コミット SHA で固定していない GitHub Actions：{ca['unpinned_count']} 件")
    for x in p.get("mcp_unpinned", [])[:max_list]:
        items.append(f".mcp.json の {x['server']}：{x['why']}")
    for x in p.get("secret_allowlist", [])[:max_list]:
        items.append(f"秘密情報のスキャンから外している：`{x['file']}:{x['line']}` `{x['path']}`")
    for x in p.get("rules_uncovered", [])[:max_list]:
        if x.get("uncovered"):
            items.append(f"paths 付きの規則がどれも当てはまらない {x['ext']} のファイル {x['uncovered']}/{x['files']} 件："
                         + ", ".join(f"`{e}`" for e in x["examples"][:3]))
    for x in p.get("version_mismatch", []):
        items.append(f"{x['runtime']} のバージョンがファイルによって違う：" +
                     "、".join(f"`{v['file']}:{v['line']}` {v['value']}" for v in x["values"][:4]))
    for x in p.get("hook_input_mismatch", []):
        items.append(f"{x['hook']}（{', '.join(x['at'])}）が失敗にするファイル：" +
                     ", ".join(f"`{f}`" for f in x["files"][:3]) + f"。{x['why']}")
    for x in p.get("linter_rule_refs", [])[:max_list]:
        items.append(f"文書が検査として挙げる ruff の `{x['code']}`（`{x['at']}`）：{x['why']}")
    c = r.get("complexity") or {}
    for s in c.get("stale_refs", [])[:max_list]:
        items.append(f"文書が指すのにリポジトリに無い：`{s['path']}:{s['line']}` `{s['ref']}`")
    for d in c.get("dead_rule_paths", [])[:max_list]:
        items.append(f"paths がどのファイルにも当てはまらない規則：`{d['path']}` {d['paths']}")
    for g in c.get("exact_duplicates", [])[:max_list]:
        items.append(f"同じ文が {g['count']} か所にある：{', '.join(g['where'][:3])}")
    for d in [d for d in c.get("near_duplicates", []) if not d["same_file"]][:max_list]:
        items.append(f"言い回しの似た規則が別のファイルにある（食い違いの候補）：{d['a']} ≒ {d['b']}")
    for d in c.get("exception_heavy", [])[:max_list]:
        items.append(f"例外や条件の多い文書：`{d['path']}`（{d['exceptions']}/{d['statements']}）")
    if c.get("over_budget"):
        items.append(f"常に読み込まれる文書の規則の文が {c['always_loaded_statements']} 個"
                     f"（目安 {c['always_loaded_budget']}）")
    if not items:
        return "スクリプトが出した候補：なし（`pitfalls`・`complexity`）。"
    head = ("スクリプトが出した候補（`pitfalls`・`complexity`）。開いて確かめたものだけを下の表に移し、"
            "違ったものは理由を付録 C に 1 行書く。この一覧は報告を出す前に消す。")
    return head + "\n\n" + "\n".join(f"- [ ] {i}" for i in items)


def render(result: dict, max_list: int) -> str:
    tpl = TEMPLATE.read_text(encoding="utf-8")
    meta = result["meta"]
    return (tpl.replace("{{repo_name}}", Path(meta["repo"]).name)
            .replace("{{repo_path}}", meta["repo"])
            .replace("{{commit}}", meta.get("commit") or "不明")
            .replace("{{date}}", dt.date.today().isoformat())
            .replace("{{modes}}", "quick")
            .replace("{{config}}", meta["config"])
            .replace("{{defect_candidates}}", _docs_to_check(result) + _candidates(result, max_list))
            .replace("{{matrix_rows}}", _rows(result))
            .replace("{{machine_summary}}", _summary(result, max_list)))
