"""スタックの検出と、パックが期待する仕組み・非機能要件の手がかりを探す。

検出は「どこに・いくつあるか」で行う。テスト・例・CI の部品・vendor の中のファイルだけでは、
そのスタックがあるとはみなさない。パターンは、英数字で始まる・終わるものに単語境界を自動で付ける
（`pyright` が "Copyright" に一致しないように）。`re:` で始まるパターンには付けない。
"""
from __future__ import annotations

import re
import tomllib
from functools import lru_cache
from pathlib import Path

from .fsutil import Repo, is_generated, is_text, line_no, match_any, text_of

PACK_DIR = Path(__file__).resolve().parents[2] / "packs"
CONFIG_GLOBS = [
    "*.toml", "*.json", "*.yml", "*.yaml", "*.cfg", "*.ini", ".*rc", ".*rc.*", "*.config.*",
    ".pre-commit-config.yaml", "Makefile", "Taskfile.yml", "justfile", ".claude/settings*.json",
    ".github/**/*", ".gitlab-ci.yml", ".gitlab/**/*", "**/package.json", "**/pyproject.toml",
    "**/.tflint.hcl", "**/.importlinter", "**/eslint.config.*", "**/.sqlfluff", "**/buildspec*.yml",
    ".githooks/*", ".husky/*", "**/tsconfig*.json", "**/*.csproj", "**/Directory.Build.props", "**/pom.xml",
    "**/build.gradle*", "**/Cargo.toml", "**/.cargo/config.toml", "**/go.mod", "**/.golangci.*",
    "**/Chart.yaml", "**/kustomization.yaml", "turbo.json", "nx.json",
    "{,*/,*/*/}*.toml", "{,*/,*/*/}*.yml", "{,*/,*/*/}*.yaml", "**/*.props", "**/*.targets", "**/*.gradle.kts",
    ".config/*.toml", "CODEOWNERS", ".github/CODEOWNERS", "docs/CODEOWNERS", ".gitattributes",
    "BUILD.bazel", "MODULE.bazel", "**/BUILD.bazel",
]
CODE_SUFFIXES = (".tf", ".hcl", ".py", ".ts", ".tsx", ".js", ".go", ".java", ".kt", ".sql", ".cs", ".rs",
                 ".rb", ".php", ".scala", ".swift", ".dart", ".yml", ".yaml", ".json", ".toml")
DOC_SUFFIXES = (".md", ".mdx", ".txt", ".rst", ".adoc", ".yaml", ".yml")
# 検出のときに無視する場所（ここにあるファイルだけでは、そのスタックがあるとみなさない）
DETECT_IGNORE_RE = re.compile(r"(^|/)(tests?|testdata|test-data|fixtures?|examples?|samples?|docs?|\.github|"
                              r"third_party|third-party|vendor|node_modules|e2e|benchmarks?)/")
# 言語の手がかり（マニフェストと拡張子）。packs の langs と、パックの無いスタックの報告に使う
LANG_SIGNS = {
    "python": (["pyproject.toml", "setup.py", "setup.cfg", "requirements.txt"], (".py",)),
    "go": (["go.mod"], (".go",)),
    "java": (["pom.xml", "build.gradle", "build.gradle.kts"], (".java",)),
    "kotlin": (["build.gradle.kts"], (".kt", ".kts")),
    "csharp": (["*.csproj", "*.sln", "*.slnx", "global.json"], (".cs",)),
    "rust": (["Cargo.toml"], (".rs",)),
    "typescript": (["tsconfig.json"], (".ts", ".tsx")),
    "javascript": (["package.json"], (".js", ".jsx", ".mjs")),
    "ruby": (["Gemfile"], (".rb",)),
    "php": (["composer.json"], (".php",)),
    "swift": (["Package.swift", "Podfile"], (".swift",)),
    "dart": (["pubspec.yaml"], (".dart",)),
    "elixir": (["mix.exs"], (".ex", ".exs")),
    "scala": (["build.sbt"], (".scala",)),
    "terraform": ([], (".tf",)),
    "sql": ([], (".sql",)),
    "helm": (["Chart.yaml"], ()),
    "kustomize": (["kustomization.yaml"], ()),
    "notebook": ([], (".ipynb",)),
}


def load_packs() -> list[dict]:
    packs = []
    for p in sorted(PACK_DIR.glob("*.toml")):
        with p.open("rb") as f:
            data = tomllib.load(f)
        data["_file"] = f"packs/{p.name}"
        packs.append(data)
    return packs


@lru_cache(maxsize=None)
def known_purposes() -> set[str]:
    """パックに出てくる目的の ID。`docs` は文書だけのリポジトリ用で、パックには出てこない。"""
    # references/40-build/purpose-profiles.md の kind の ID
    ids = {"web-service", "api", "frontend", "iac", "iac-module", "data-pipeline", "library", "sdk", "cli", "docs"}
    for pk in load_packs():
        for item in [*pk.get("expect", []), *pk.get("nfr", [])]:
            ids.update(item.get("purposes") or [])
    return ids


def _compile(p: str) -> re.Pattern:
    if p.startswith("re:"):
        return re.compile(p[3:])
    pre = r"(?<![\w-])" if p[:1].isalnum() else ""
    post = r"(?![\w-])" if p[-1:].isalnum() else ""
    return re.compile(pre + p + post)


def _corpus(repo: Repo, scope: str, gate_files: list[str]) -> list[str]:
    if scope == "code":
        files = [f for f in repo.files if f.endswith(CODE_SUFFIXES) and is_text(f)]
    elif scope == "docs":
        files = [f for f in repo.files if f.endswith(DOC_SUFFIXES)]
    else:
        files = sorted(set(match_any(repo, CONFIG_GLOBS)) | set(gate_files))
    return [f for f in files if not is_generated(f)]


@lru_cache(maxsize=None)
def _combined(patterns: tuple[str, ...]) -> re.Pattern:
    """パターンの一覧を 1 つの正規表現にまとめ、1 ファイルを 1 回の走査で調べる。"""
    parts = []
    for p in patterns:
        rx = _compile(p)
        src = rx.pattern
        # インラインのフラグ（(?is) など）は先頭にしか置けないので、グループのフラグに直す
        m = re.match(r"^\(\?([aiLmsux]+)\)", src)
        if m:
            src = f"(?{m.group(1)}:{src[m.end():]})"
        parts.append(f"(?:{src})")
    return re.compile("|".join(parts))


@lru_cache(maxsize=None)
def _required_literal(p: str) -> str | None:
    """パターンが一致するために必ず含まれる先頭の文字列。これが本文に無ければ正規表現を実行しない。"""
    if p.startswith("re:"):
        return None
    depth = 0
    for c in p:
        depth += c == "("
        depth -= c == ")"
        if c == "|" and depth == 0:
            return None
    out, i = "", 0
    while i < len(p):
        c = p[i]
        if c.isalnum() or c in "_-/:@=\"'":
            out += c
        elif c == "\\" and i + 1 < len(p) and p[i + 1] in ".-/[](){}+*?$^|":
            out += p[i + 1]
            i += 1
        else:
            if c in "?*{" and out:
                out = out[:-1]
            break
        i += 1
    return out if len(out) >= 3 else None


STUB_RE = re.compile(r"_?not[-_ ]implemented|NotImplemented|TODO:?\s*implement|未実装", re.I)
TASK_RUNNERS = ("Taskfile.yml", "Taskfile.yaml", "Makefile", "justfile")


def _is_desc_or_stub(f: str, text: str, pos: int, head: str) -> bool:
    """タスクランナーで、説明の行（desc:）の一致と、中身が未実装のタスクの中の一致は数えない。

    「security: desc: gitleaks…」と書いてあっても、cmds が `_not-implemented` だけなら何も検査していない。
    """
    if not f.rsplit("/", 1)[-1].startswith(TASK_RUNNERS):
        return False
    if head.startswith(("desc:", "summary:")):
        return True
    lines = text.splitlines()
    idx = line_no(text, pos) - 1
    if f.endswith(("Taskfile.yml", "Taskfile.yaml")):
        # 2 字下げのキーをタスクの始まりとみなす
        start = next((i for i in range(idx, -1, -1) if re.match(r"^  [\w:.-]+\s*:\s*$", lines[i])), None)
        if start is None:
            return False
        end = next((i for i in range(start + 1, len(lines)) if re.match(r"^  ?\S", lines[i])), len(lines))
    else:
        start = next((i for i in range(idx, -1, -1) if re.match(r"^[\w.-]+\s*:", lines[i])), None)
        if start is None:
            return False
        end = next((i for i in range(start + 1, len(lines)) if lines[i] and not lines[i].startswith(("\t", " "))),
                   len(lines))
    return bool(STUB_RE.search("\n".join(lines[start:end])))


def _search(repo: Repo, files: list[str], patterns: list[str], limit: int = 3) -> list[str]:
    if not patterns:
        return []
    lits = [(p, _required_literal(p)) for p in patterns]
    always = tuple(p for p, lit in lits if lit is None)
    hits = []
    for f in files:
        text = text_of(repo, f)
        if not text:
            continue
        cand = always + tuple(p for p, lit in lits if lit is not None and lit in text)
        if not cand:
            continue
        try:
            it = _combined(cand).finditer(text)
        except re.error:
            it = (m for p in cand for m in _compile(p).finditer(text))
        for m in it:
            # コメントの行の一致は数えない（「mypy は後で入れる」のような記述で見つかったことにしない）
            ls = text.rfind("\n", 0, m.start()) + 1
            head = text[ls:m.start()].lstrip()
            if head.startswith(("#", "//", "--", ";", "<!--")) and not f.endswith((".md", ".mdx", ".rst", ".txt")):
                continue
            if _is_desc_or_stub(f, text, m.start(), head):
                continue
            hits.append(f"{f}:{line_no(text, m.start())}")
            break
        if len(hits) >= limit:
            break
    return hits


def languages(repo: Repo) -> dict[str, dict]:
    """言語ごとに、マニフェストの場所と、検出の対象外の場所を除いたファイル数を数える。"""
    out = {}
    for lang, (manifests, suffixes) in LANG_SIGNS.items():
        man = [f for f in match_any(repo, [m if "/" in m else f"**/{m}" for m in manifests])
               if not DETECT_IGNORE_RE.search(f)] if manifests else []
        n = sum(1 for f in repo.files if suffixes and f.endswith(suffixes) and not DETECT_IGNORE_RE.search(f))
        if man or n >= 3:
            out[lang] = {"manifests": man[:5], "files": n}
    return out


def _detect(repo: Repo, meta: dict) -> tuple[bool, list[str], int]:
    ignore = meta.get("detect_ignore", [])
    hits = [f for f in match_any(repo, meta.get("detect", []))
            if not DETECT_IGNORE_RE.search(f) and not (ignore and match_any_one(f, ignore))]
    # ファイルの中身で検出するもの（例：Cargo.toml の [workspace]、package.json の "workspaces"）
    for glob, pat in meta.get("detect_text", []):
        rx = re.compile(pat)
        for f in match_any(repo, [glob]):
            if not DETECT_IGNORE_RE.search(f) and rx.search(text_of(repo, f) or ""):
                hits.append(f)
                break
    need = int(meta.get("detect_min", 1))
    return len(hits) >= need, hits[:5], len(hits)


def match_any_one(rel: str, patterns: list[str]) -> bool:
    from .fsutil import glob_match
    return any(glob_match(p, rel) for p in patterns)


def analyze(repo: Repo, gate_files: list[str], spec_files: list[str],
            purposes: list[str] | None = None, declared: list[str] | None = None) -> dict:
    packs = load_packs()
    langs = languages(repo)
    corpora: dict[str, list[str]] = {}
    out: dict = {}
    covered_langs: set[str] = set()
    for pk in packs:
        meta = pk.get("pack", {})
        pid = meta.get("id")
        if meta.get("always"):
            detected, evidence, count = True, [], 0
        elif declared and pid in declared:
            detected, evidence, count = True, ["（harness-audit.toml の [stacks] declared で宣言）"], 0
        else:
            detected, evidence, count = _detect(repo, meta)
        if not detected:
            out[pid] = {"name": meta.get("name"), "detected": False, "pack": pk["_file"],
                        "weak_evidence": evidence}
            continue
        covered_langs.update(meta.get("langs", []))
        expects = []
        for ex in pk.get("expect", []):
            na = None
            if ex.get("langs") and not set(ex["langs"]) & set(langs):
                na = f"対象の言語（{', '.join(ex['langs'])}）が無い"
            elif ex.get("purposes") and purposes and not set(ex["purposes"]) & set(purposes):
                na = f"目的（{', '.join(purposes)}）に当てはまらない"
            found = []
            if na is None:
                if ex.get("search_in"):
                    files_in = [f for f in match_any(repo, ex["search_in"]) if not is_generated(f)]
                    found += _search(repo, files_in, ex.get("text", []))
                elif ex.get("files"):
                    found += [f for f in match_any(repo, ex["files"], limit=6) if not is_generated(f)][:3]
                if ex.get("text") and not found and not ex.get("search_in"):
                    scope = ex.get("scope", "config")
                    corpora.setdefault(scope, _corpus(repo, scope, gate_files))
                    found += _search(repo, corpora[scope], ex["text"])
            expects.append({"id": ex["id"], "stage": ex["stage"], "concern": ex["concern"],
                            "what": ex["what"], "found": bool(found), "evidence": found[:3],
                            "not_applicable": na})
        nfrs = []
        for n in pk.get("nfr", []):
            if n.get("purposes") and purposes and not set(n["purposes"]) & set(purposes):
                continue
            docs = spec_files or [f for f in repo.files if f.endswith((".md", ".yaml", ".yml"))]
            docs = [f for f in docs if not is_generated(f)]
            spec_hits = _search(repo, docs, n.get("spec_keywords", []), limit=10)
            corpora.setdefault("code", _corpus(repo, "code", gate_files))
            code_hits = _search(repo, corpora["code"], n.get("code_patterns", []), limit=10)
            nfrs.append({"id": n["id"], "concern": n["concern"], "what": n["what"],
                         "spec_hits": spec_hits, "code_hits": code_hits})
        out[pid] = {"name": meta.get("name"), "detected": True, "pack": pk["_file"],
                    "detect_evidence": evidence, "detect_count": count,
                    # ルートの定義ファイル（pyproject.toml など）が 1 つあれば、それだけで確度は十分とみる
                    "confidence": "normal" if any("/" not in h for h in evidence)
                    or not (count and count < max(2, int(meta.get("detect_min", 1)) * 2)) else "low",
                    "expects": expects, "nfr": nfrs,
                    "probes": [p["id"] for p in pk.get("probe", [])],
                    "tasks": [t["id"] for t in pk.get("task", [])]}
    return out


def unpacked_languages(stacks: dict, langs: dict) -> list[str]:
    """言語は見つかったが、それを扱うパックが検出されていないもの。採点表に手作業で行を加える候補。"""
    covered: set[str] = set()
    pack_langs = {}
    for pk in load_packs():
        meta = pk.get("pack", {})
        pack_langs[meta.get("id")] = set(meta.get("langs", []))
    for pid, st in stacks.items():
        if st.get("detected"):
            covered |= pack_langs.get(pid, set())
    return sorted(l for l in langs if l not in covered)

