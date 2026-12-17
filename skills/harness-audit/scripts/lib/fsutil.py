"""ファイルの列挙・読み込み・glob の照合。

対象リポジトリは読むだけで、書き込みは一切しない。
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

MAX_TEXT_BYTES = 1_000_000  # これより大きいファイルは本文を読まない

TEXT_SUFFIXES = {
    ".md", ".mdx", ".txt", ".rst", ".adoc",
    ".py", ".pyi", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".vue", ".svelte",
    ".go", ".java", ".kt", ".kts", ".rb", ".rs", ".cs", ".php", ".scala",
    ".sh", ".bash", ".ps1", ".bat", ".cmd",
    ".sql", ".tf", ".tfvars", ".hcl",
    ".yml", ".yaml", ".json", ".jsonc", ".toml", ".ini", ".cfg", ".conf", ".xml",
    ".html", ".css", ".scss",
    ".csproj", ".props", ".targets", ".sln", ".slnx", ".gradle", ".swift", ".dart", ".ex", ".exs",
    ".bzl", ".bazel", ".nix", ".cue", ".tpl", ".gotmpl", ".ipynb", ".lock", ".mod", ".work",
}
TEXT_NAMES = {
    "Makefile", "makefile", "GNUmakefile", "Taskfile", "justfile", "Justfile", "Dockerfile",
    "Jenkinsfile", "CODEOWNERS", "pre-commit", "pre-push", "commit-msg", ".sqlfluff",
    ".editorconfig", ".gitignore", ".gitattributes", ".importlinter", ".python-version",
    ".tool-versions", ".nvmrc", ".node-version", ".terraform-version",
    "Gemfile", "Rakefile", "Earthfile", "Brewfile", "BUILD", "WORKSPACE", "Podfile", "Procfile",
    ".golangci.yml", ".golangci.yaml", ".golangci.toml",
}

# 生成物・ロックファイル。設定や文書として本文を検索しない
GENERATED_RE = re.compile(
    r"(^|/)(([^/]*[-_.])?lock\.(json|yaml|yml|toml)|[^/]*\.lock|bun\.lockb|\.terraform\.lock\.hcl|go\.sum|"
    r"[^/]*\.min\.(js|css)|[^/]*\.snap|[^/]*\.map)$", re.I)


def is_generated(rel: str) -> bool:
    return bool(GENERATED_RE.search(rel))


@dataclass
class Repo:
    root: Path
    exclude: list[str]
    files: list[str] = field(default_factory=list)  # ルートからの相対パス（/ 区切り）

    def abs(self, rel: str) -> Path:
        return self.root / rel


def _excluded(rel: str, exclude: list[str]) -> bool:
    parts = rel.split("/")
    for pat in exclude:
        if "/" in pat:
            # 子フォルダの中の .claude/worktrees なども外す（入れ子のプロジェクトがそれぞれ worktree を持つ）
            p = pat.strip("/")
            if rel == p or rel.startswith(p + "/") or rel.endswith("/" + p) or f"/{p}/" in rel:
                return True
        elif pat in parts:
            return True
    return False


def scan(root: Path, exclude: list[str]) -> Repo:
    repo = Repo(root=root, exclude=exclude)
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = os.path.relpath(dirpath, root).replace("\\", "/")
        rel_dir = "" if rel_dir == "." else rel_dir
        keep = []
        for d in dirnames:
            rel = f"{rel_dir}/{d}" if rel_dir else d
            if not _excluded(rel, exclude):
                keep.append(d)
        dirnames[:] = keep
        for name in filenames:
            rel = f"{rel_dir}/{name}" if rel_dir else name
            if not _excluded(rel, exclude):
                repo.files.append(rel)
    repo.files.sort()
    return repo


def is_text(rel: str) -> bool:
    name = rel.rsplit("/", 1)[-1]
    if name in TEXT_NAMES:
        return True
    suffix = os.path.splitext(name)[1].lower()
    return suffix in TEXT_SUFFIXES or name.startswith(".eslintrc") or name.startswith(".prettierrc")


@lru_cache(maxsize=None)
def read_text(path: str) -> str:
    p = Path(path)
    try:
        if p.stat().st_size > MAX_TEXT_BYTES:
            return ""
        data = p.read_bytes()
    except OSError:
        return ""
    for enc in ("utf-8", "utf-8-sig", "cp932"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def text_of(repo: Repo, rel: str) -> str:
    return read_text(str(repo.abs(rel)))


def line_count(repo: Repo, rel: str) -> int:
    text = text_of(repo, rel)
    return text.count("\n") + (1 if text and not text.endswith("\n") else 0)


def line_no(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


# ---- glob ----

def _expand_braces(pat: str) -> list[str]:
    m = re.search(r"\{([^{}]*)\}", pat)
    if not m:
        return [pat]
    out = []
    for alt in m.group(1).split(","):
        out.extend(_expand_braces(pat[: m.start()] + alt + pat[m.end():]))
    return out


@lru_cache(maxsize=None)
def glob_regex(pat: str) -> re.Pattern:
    """`**`・`*`・`?`・`{a,b}` に対応した glob を正規表現にする。"""
    alts = []
    pat = pat.strip()
    while pat.startswith("./"):
        pat = pat[2:]
    pat = pat.lstrip("/")
    for p in _expand_braces(pat):
        i, out = 0, ""
        while i < len(p):
            c = p[i]
            if p.startswith("**/", i):
                out += r"(?:.*/)?"
                i += 3
            elif p.startswith("**", i):
                out += r".*"
                i += 2
            elif c == "*":
                out += r"[^/]*"
                i += 1
            elif c == "?":
                out += r"[^/]"
                i += 1
            else:
                out += re.escape(c)
                i += 1
        alts.append(out)
    return re.compile(r"^(?:" + "|".join(alts) + r")$")


def glob_match(pat: str, rel: str) -> bool:
    return bool(glob_regex(pat).match(rel))


@lru_cache(maxsize=None)
def _combined(patterns: tuple[str, ...]) -> re.Pattern:
    """glob の一覧を 1 つの正規表現にまとめる（大きなリポジトリでの照合を速くする）。"""
    parts = [glob_regex(p).pattern[1:-1] for p in patterns]
    return re.compile("^(?:" + "|".join(parts) + ")$")


def match_any(repo: Repo, patterns: list[str], limit: int = 0) -> list[str]:
    if not patterns:
        return []
    rx = _combined(tuple(patterns))
    hits = []
    for rel in repo.files:
        if rx.match(rel):
            hits.append(rel)
            if limit and len(hits) >= limit:
                break
    return hits
