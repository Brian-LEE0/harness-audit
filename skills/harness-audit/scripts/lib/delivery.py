"""③読み込み：何が自動で読み込まれ、規則まで何回リンクをたどるかを測る。"""
from __future__ import annotations

import posixpath
import re
from collections import deque

from .fsutil import Repo, glob_match, line_count, line_no, text_of
from .inventory import all_harness_docs

IMPORT_RE = re.compile(r"(?m)(?:^|\s)@((?:\.{1,2}/|~/)?[\w.\-/]+\.(?:md|txt|toml|json|ya?ml))\b")
# Claude Code reads imports with "/" only; a backslash path is never loaded, even on Windows
IMPORT_BS_RE = re.compile(r"(?m)(?:^|\s)@((?:\.{1,2}[\\/]|~[\\/])?[\w.\-]+(?:[\\/][\w.\-]+)*\\[\w.\-\\/]*\.(?:md|txt|toml|json|ya?ml))\b")
MAX_IMPORT_DEPTH = 4  # code.claude.com/docs/en/memory: imports nest up to four hops
MDLINK_RE = re.compile(r"\[[^\]\n]*\]\(\s*<?([^)\s>#]+)(?:#[^)\s]*)?>?(?:\s+\"[^\"]*\")?\s*\)")
TICK_RE = re.compile(r"`((?:\.{1,2}/)?[\w.\-]+(?:/[\w.\-]+)+\.(?:md|toml|ya?ml|json))`")
CODE_FENCE_RE = re.compile(r"(?ms)^```.*?^```")


def _strip_fences(text: str) -> str:
    return CODE_FENCE_RE.sub(lambda m: "\n" * m.group(0).count("\n"), text)


def _resolve(repo: Repo, src: str, target: str) -> str | None:
    if re.match(r"^[a-z]+:", target) or target.startswith("~"):
        return None
    base = posixpath.dirname(src)
    cands = []
    if target.startswith("/"):
        cands.append(target.lstrip("/"))
    else:
        cands.append(posixpath.normpath(posixpath.join(base, target)))
        cands.append(posixpath.normpath(target))
    for c in cands:
        if c in repo.fileset:
            return c
        if c.rstrip("/") in repo.dirset:
            return c.rstrip("/") + "/"
    return None


def edges_of(repo: Repo, src: str) -> dict:
    text = _strip_fences(text_of(repo, src))
    imports, links, missing = [], [], []
    for m in IMPORT_RE.finditer(text):
        t = m.group(1)
        r = _resolve(repo, src, t)
        if r:
            imports.append(r)
        elif not t.startswith("~"):
            missing.append({"kind": "import", "target": t, "line": line_no(text, m.start())})
    for m in IMPORT_BS_RE.finditer(text):
        missing.append({"kind": "import", "target": m.group(1), "line": line_no(text, m.start()),
                        "backslash": True})
    for rx, kind in ((MDLINK_RE, "link"), (TICK_RE, "path")):
        for m in rx.finditer(text):
            t = m.group(1)
            if re.match(r"^[a-z]+:", t) or t.startswith("#"):
                continue
            r = _resolve(repo, src, t)
            if r:
                links.append(r)
            elif kind == "link":
                missing.append({"kind": "link", "target": t, "line": line_no(text, m.start())})
    return {"imports": imports, "links": links, "missing": missing}


def analyze(repo: Repo, inv: dict, cfg: dict) -> dict:
    repo.fileset = set(repo.files)
    dirs = set()
    for f in repo.files:
        parts = f.split("/")[:-1]
        for i in range(1, len(parts) + 1):
            dirs.add("/".join(parts[:i]))
    repo.dirset = dirs

    budgets = cfg["budgets"]
    out: dict = {}

    # 常に読み込まれるもの：ルートの CLAUDE.md とその @import（再帰）、paths の無い rules。
    # v2.1.277 以降の既定では、ルートに CLAUDE.md・.claude/CLAUDE.md・CLAUDE.local.md が無いときに限り AGENTS.md を直接読む
    always, import_rows = [], []
    roots = [f for f in ("CLAUDE.md", ".claude/CLAUDE.md", "CLAUDE.local.md") if f in repo.fileset]
    out["agents_md_direct"] = False
    if not roots:
        roots = [f for f in ("AGENTS.md", ".claude/AGENTS.md") if f in repo.fileset]
        out["agents_md_direct"] = bool(roots)
    queue = deque((f, 0) for f in roots)
    seen = set(roots)
    while queue:
        cur, depth = queue.popleft()
        always.append(cur)
        e = edges_of(repo, cur)
        for t in e["imports"]:
            import_rows.append({"from": cur, "to": t, "exists": True})
            if depth >= MAX_IMPORT_DEPTH:
                import_rows[-1]["too_deep"] = True  # exists, but Claude Code stops before this hop
                continue
            if t not in seen and not t.endswith("/"):
                seen.add(t)
                queue.append((t, depth + 1))
        for mi in e["missing"]:
            if mi["kind"] == "import":
                row = {"from": cur, "to": mi["target"], "exists": False, "line": mi["line"]}
                if mi.get("backslash"):
                    row["backslash"] = True
                import_rows.append(row)
    for r in inv["claude_rules"]:
        if not r["paths"]:
            always.append(r["path"])
    always_rows = [{"path": f, "lines": line_count(repo, f)} for f in always]
    total = sum(r["lines"] for r in always_rows)
    out["always_loaded"] = {"files": always_rows, "total_lines": total,
                            "budget": budgets["always_loaded_lines"],
                            "over_budget": total > budgets["always_loaded_lines"]}
    out["imports"] = import_rows
    out["agents_md_imported"] = any(r["to"] == "AGENTS.md" and r["exists"] for r in import_rows)

    # paths 付きの rules が実際のファイルに一致するか
    rp = []
    for r in inv["claude_rules"]:
        if not r["paths"]:
            continue
        counts = {p: sum(1 for f in repo.files if glob_match(p, f)) for p in r["paths"]}
        rp.append({"path": r["path"], "paths": r["paths"], "matches": counts,
                   "dead": all(c == 0 for c in counts.values())})
    out["rules_paths"] = rp

    # エントリーポイントからのリンクをたどる回数（BFS）
    start = set(always)
    start.update(r["path"] for r in inv["claude_rules"])          # パスが合えば読み込まれる
    start.update(e["path"] for e in inv["entry"]["nested_claude_md"])
    dist = {f: 0 for f in start}
    queue = deque(start)
    while queue:
        cur = queue.popleft()
        if cur.endswith("/") or not cur.endswith((".md", ".mdx", ".txt")):
            continue
        e = edges_of(repo, cur)
        for t in e["imports"] + e["links"]:
            if t not in dist:
                dist[t] = dist[cur] + 1
                queue.append(t)
                if t.endswith("/"):  # フォルダへのリンクは、その直下の md を 1 回で開けるとみなす
                    for f in repo.files:
                        if f.startswith(t) and "/" not in f[len(t):] and f.endswith(".md") and f not in dist:
                            dist[f] = dist[t] + 1
                            queue.append(f)
    targets = [r["path"] for r in inv["rule_docs"]["files"]]
    targets += [s["path"] for s in inv["skills"]] + [a["path"] for a in inv["agents"]]
    targets += [e["path"] for e in inv["entry"]["root"]]
    targets += inv["specs"][:200] + inv["adr"][:200]
    hops = {}
    for t in dict.fromkeys(targets):
        hops[t] = dist.get(t)
    out["hops"] = hops
    max_hops = budgets["max_hops"]
    out["hops_summary"] = {
        "rule_docs_total": len(inv["rule_docs"]["files"]),
        "rule_docs_unreachable": [r["path"] for r in inv["rule_docs"]["files"] if dist.get(r["path"]) is None],
        "rule_docs_far": [r["path"] for r in inv["rule_docs"]["files"]
                          if dist.get(r["path"]) is not None and dist[r["path"]] > max_hops],
        "max_hops_budget": max_hops,
    }

    # 行数の予算
    over = []
    imported = {r["path"] for r in out["always_loaded"]["files"]}
    for e in inv["entry"]["root"] + inv["entry"]["nested_claude_md"] + inv["entry"]["nested_agents_md"]:
        # CLAUDE.md から読み込まれている AGENTS.md は、エントリーポイントそのものなので CLAUDE.md の目安で見る
        thin_index = e["path"].endswith("AGENTS.md") and e["path"] not in imported
        limit = budgets["agents_md_lines"] if thin_index else budgets["claude_md_lines"]
        if e["lines"] > limit:
            over.append({"path": e["path"], "lines": e["lines"], "budget": limit,
                         "level": "near" if e["lines"] <= limit * 1.2 else "over"})
    for r in inv["claude_rules"]:
        if r["lines"] > budgets["rule_file_lines"]:
            over.append({"path": r["path"], "lines": r["lines"], "budget": budgets["rule_file_lines"]})
    for s in inv["skills"]:
        if s["lines"] > budgets["skill_md_lines"]:
            over.append({"path": s["path"], "lines": s["lines"], "budget": budgets["skill_md_lines"]})
    out["budgets"] = over

    # 既定（claude-md-or-agents-md）では、同じフォルダか祖先に CLAUDE.md があると AGENTS.md は読まれない。
    # @AGENTS.md で読み込んでいない AGENTS.md だけを挙げる。CLAUDE.md の無いフォルダの AGENTS.md は直接読まれる（v2.1.277 以降）
    files = set(repo.files)
    claude_names = ("CLAUDE.md", ".claude/CLAUDE.md", "CLAUDE.local.md")
    agents_only = []
    for f in sorted(files):
        if f == "AGENTS.md" or f.endswith("/AGENTS.md"):
            d = f[: -len("AGENTS.md")]
            if d.endswith(".claude/"):
                d = d[: -len(".claude/")]
            parts = d.rstrip("/").split("/") if d else []
            anc = ["/".join(parts[:i]) + "/" if i else "" for i in range(len(parts) + 1)]
            claude_here = [a + n for a in anc for n in claude_names if a + n in files]
            if not claude_here:
                continue
            if not any("AGENTS.md" in (text_of(repo, c) or "") for c in claude_here):
                agents_only.append(f + f"（{claude_here[-1]} があるので直接は読まれず、@AGENTS.md も無い）")
    out["agents_md_not_loaded_by_claude"] = agents_only

    # リンク切れ（ハーネスの文書から）
    broken = []
    for f in all_harness_docs(inv):
        for mi in edges_of(repo, f)["missing"]:
            broken.append({"from": f, **mi})
    out["broken_links"] = broken
    return out
