"""ハーネスの複雑さ：規則の数・例外の多さ・入れ子の深さ、似た規則の重複、どこも指さなくなった規則を測る。

どれも候補を出すだけで、欠陥かどうかは開いて確かめる（SKILL.md の手順 3）。
"""
from __future__ import annotations

import bisect
import re
from collections import defaultdict

from .fsutil import Repo, glob_match, glob_regex, text_of
from .inventory import all_harness_docs

FENCE_RE = re.compile(r"(?ms)^\s*```.*?^\s*```")
FRONTMATTER_RE = re.compile(r"(?s)\A---\n.*?\n---\n")
ITEM_RE = re.compile(r"^(\s*)(?:[-*+]|\d+[.)])\s+(.*\S)")
TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{3,}")
# 例外・条件の言い回し。多いほど、規則を読んでも結論が 1 つに決まりにくい
EXCEPTION_RE = re.compile(
    r"(ただし|但し|例外|を除き|を除く|を除いて|場合を除|に限り|に限って|でなければ|"
    r"\bunless\b|\bexcept\b|\bexcluding\b|\bother than\b|\bif not\b|\bexception\b)", re.I)
# 文書に書かれたファイルやフォルダの参照（バッククォートの中）
TICK_RE = re.compile(r"`([^`\n]{2,120})`")
PATH_EXT = ("md", "py", "ts", "tsx", "js", "jsx", "mjs", "cjs", "json", "yml", "yaml", "toml", "tf",
            "tfvars", "sql", "sh", "ps1", "go", "rs", "java", "kt", "cs", "rb", "php", "cfg", "ini",
            "hcl", "txt", "csv", "lock")
PATH_TOKEN_RE = re.compile(r"^\.?[\w@.\-]+(?:/[\w@.\-*{},]+)*/?$")


def _body(text: str) -> str:
    """コードブロックと frontmatter を、行番号を保ったまま空にする。"""
    blank = lambda m: "\n" * m.group(0).count("\n")
    return FENCE_RE.sub(blank, FRONTMATTER_RE.sub(blank, text))


def statements(text: str) -> list[tuple[int, int, str]]:
    """規則の文の候補（箇条書きの項目と表の行）を (行, 入れ子の深さ, 本文) で返す。"""
    lines = _body(text).splitlines()
    out = []
    for i, line in enumerate(lines, 1):
        m = ITEM_RE.match(line)
        if m:
            indent = len(m.group(1).replace("\t", "  "))
            out.append((i, indent // 2, m.group(2)))
            continue
        s = line.strip()
        if not s.startswith("|") or TABLE_SEP_RE.match(s):
            continue
        # 表の見出し行（次の行が区切り行）は規則ではない
        if i < len(lines) and TABLE_SEP_RE.match(lines[i].strip()):
            continue
        out.append((i, 0, s.strip("|").strip()))
    return out


def _norm(t: str) -> str:
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"[*_`>#|]", "", t).lower()
    return re.sub(r"[\s、。，．,.:;：；!?！？()（）「」『』\[\]\-–—/・]+", "", t)


def _shingles(t: str, n: int = 3) -> set[str]:
    return {t[i:i + n] for i in range(max(1, len(t) - n + 1))}


def exact_duplicates(items: list[dict], min_chars: int = 20, limit: int = 15) -> list[dict]:
    """同じ文が複数の場所にあるもの。写した箇所の数が多い順に、1 つの文を 1 件として出す。"""
    groups: dict[str, list[dict]] = defaultdict(list)
    for it in items:
        n = _norm(it["text"])
        if len(n) >= min_chars:
            groups[n].append(it)
    out = [{"count": len(v), "files": len({i["path"] for i in v}), "text": v[0]["text"][:120],
            "where": [f"{i['path']}:{i['line']}" for i in v[:8]]}
           for v in groups.values() if len({i["path"] for i in v}) > 1]
    out.sort(key=lambda g: -g["count"])
    return out[:limit]


def near_duplicates(items: list[dict], threshold: float = 0.6, min_chars: int = 20,
                    limit: int = 30) -> list[dict]:
    """文字の 3-gram の重なり（Jaccard）で、言い回しが違うだけの規則の組を探す。
    まったく同じ文は exact_duplicates に任せ、ここでは 1 つの文につき 1 回だけ比べる。"""
    rows, seen = [], set()
    for it in items:
        n = _norm(it["text"])
        if len(n) >= min_chars and n not in seen:
            seen.add(n)
            rows.append((it, n, _shingles(n)))
    rows = rows[:3000]
    index: dict[str, list[int]] = defaultdict(list)
    for k, (_, _, sh) in enumerate(rows):
        for s in sh:
            index[s].append(k)
    pairs = []
    for k, (it, n, sh) in enumerate(rows):
        shared: dict[int, int] = defaultdict(int)
        for s in sh:
            for j in index[s]:
                if j > k:
                    shared[j] += 1
        for j, c in shared.items():
            other = rows[j]
            sim = c / (len(sh) + len(other[2]) - c)
            if sim >= threshold:
                pairs.append({"similarity": round(sim, 2),
                              "a": f"{it['path']}:{it['line']}", "b": f"{other[0]['path']}:{other[0]['line']}",
                              "same_file": it["path"] == other[0]["path"], "exact": n == other[1],
                              "text_a": it["text"][:120], "text_b": other[0]["text"][:120]})
    # 別のファイルにある組を先に出す。正本が 2 つになっている疑いが強い
    pairs.sort(key=lambda p: (p["same_file"], -p["similarity"]))
    return pairs[:limit]


class _Index:
    """文書に書かれたパスがあるかを引く表。ファイルごとに照合すると、大きなリポジトリで遅くなる。"""

    def __init__(self, repo: Repo):
        self.repo = repo
        self.names: set[str] = set()
        for f in repo.files:
            parts = f.split("/")
            # ファイルとフォルダのパスの、途中から途中までの部分をすべて入れる（相対パス・途中から書いたパスに当てるため）
            for end in range(1, len(parts) + 1):
                for start in range(end):
                    self.names.add("/".join(parts[start:end]))
        self.sorted = sorted(self.names)
        self.globs: dict[str, bool] = {}

    def exists(self, tok: str) -> bool:
        tok = tok.rstrip("/")
        if any(ch in tok for ch in "*{"):
            if tok not in self.globs:
                # 途中のフォルダから書いた glob（pipeline/*.py）も当てる
                rxs = [glob_regex(tok), glob_regex("**/" + tok)]
                self.globs[tok] = any(rx.match(f) for f in self.repo.files for rx in rxs)
            return self.globs[tok]
        return tok in self.names

    def has_prefix(self, tok: str) -> bool:
        """`decisions/00` のように、名前の先頭だけを書いた参照。"""
        i = bisect.bisect_left(self.sorted, tok)
        return i < len(self.sorted) and self.sorted[i].startswith(tok)


def _normpath(base: str, tok: str) -> str | None:
    """文書のフォルダから見た相対パスを、ルートからのパスにする。ルートより上を指すなら None。"""
    parts = base.split("/") if base else []
    for seg in tok.split("/"):
        if seg in ("", "."):
            continue
        if seg == "..":
            if not parts:
                return None
            parts.pop()
        else:
            parts.append(seg)
    return "/".join(parts)


# パスに見えるがパスではないもの：git の参照、日付や番号の置き場所を示す書き方
NOT_PATH_RE = re.compile(r"^(origin|upstream|refs|heads|remotes)/|\.\.\.|(^|[/\-_.])(NN+|[Xx]{2,}|YYYY|MM|DD|N)([/\-_.*]|$)")


def stale_refs(repo: Repo, docs: list[str], limit: int = 60) -> list[dict]:
    """文書がバッククォートで指すファイル・フォルダのうち、リポジトリに無いもの。"""
    idx = _Index(repo)
    root_name = repo.root.name
    out = []
    for doc in docs:
        body = _body(text_of(repo, doc))
        base = doc.rsplit("/", 1)[0] if "/" in doc else ""
        for i, line in enumerate(body.splitlines(), 1):
            for m in TICK_RE.finditer(line):
                tok = m.group(1).strip()
                if " " in tok or "://" in tok or tok.startswith(("~", "$", "/", "-", "<", "@", ".env")):
                    continue
                if not PATH_TOKEN_RE.match(tok) or re.fullmatch(r"\.{0,2}/?|\.\w+", tok) or NOT_PATH_RE.search(tok):
                    continue
                has_ext = re.search(r"\.(" + "|".join(PATH_EXT) + r")$", tok.rstrip("/"))
                if "/" not in tok and not has_ext:
                    continue
                if tok.startswith(root_name + "/"):
                    tok_r = tok[len(root_name) + 1:]
                else:
                    tok_r = tok
                local = _normpath(base, tok_r)
                if local is None:
                    continue  # リポジトリの外を指している
                plain = tok_r[2:] if tok_r.startswith("./") else tok_r
                if idx.exists(plain) or idx.exists(local):
                    continue
                # 「モジュール名.属性名」の書き方は、パスではない
                if not has_ext and "." in plain.rsplit("/", 1)[-1]:
                    continue  # module.ATTRIBUTE
                if not has_ext:
                    # 拡張子の無い参照は、先頭のフォルダがどこにも無ければ、パスではないとみなす
                    # （GitHub の owner/repo、ブランチ名など）。名前の先頭だけを書いた参照も許す
                    first = plain.split("/")[0]
                    if first not in idx.names or idx.has_prefix(plain) or idx.has_prefix(local):
                        continue
                out.append({"path": doc, "line": i, "ref": tok})
    return out[:limit]


def dead_rule_paths(repo: Repo, inv: dict) -> list[dict]:
    """`paths:` の glob がどのファイルにも当てはまらない規則。その規則は読み込まれない。"""
    out = []
    for r in inv["claude_rules"]:
        dead = [p for p in r["paths"] if not any(glob_match(p, f) for f in repo.files)]
        if dead and len(dead) == len(r["paths"]):
            out.append({"path": r["path"], "paths": dead, "all_dead": True})
        elif dead:
            out.append({"path": r["path"], "paths": dead, "all_dead": False})
    return out


def analyze(repo: Repo, inv: dict, deliv: dict, cfg: dict) -> dict:
    docs = all_harness_docs(inv)
    always = {f["path"] for f in deliv.get("always_loaded", {}).get("files", [])}
    per_doc, items = [], []
    for f in docs:
        text = text_of(repo, f)
        st = statements(text)
        exc = sum(1 for _, _, t in st if EXCEPTION_RE.search(t))
        per_doc.append({"path": f, "statements": len(st), "exceptions": exc,
                        "max_depth": max((d for _, d, _ in st), default=0), "always_loaded": f in always})
        items += [{"path": f, "line": n, "text": t} for n, _, t in st]
    budget = cfg["budgets"].get("always_loaded_rules", 150)
    always_n = sum(d["statements"] for d in per_doc if d["always_loaded"])
    per_doc.sort(key=lambda d: -d["statements"])
    return {
        "docs": len(docs),
        "statements_total": sum(d["statements"] for d in per_doc),
        "always_loaded_statements": always_n,
        "always_loaded_budget": budget,
        "over_budget": always_n > budget,
        "exception_heavy": [d for d in per_doc if d["statements"] >= 10 and d["exceptions"] * 5 >= d["statements"]],
        "deep_nesting": [d for d in per_doc if d["max_depth"] >= 3],
        "per_doc_top": per_doc[:15],
        "exact_duplicates": exact_duplicates(items),
        "near_duplicates": near_duplicates(items),
        "stale_refs": stale_refs(repo, docs),
        "dead_rule_paths": dead_rule_paths(repo, inv),
    }
