"""見落としやすい設定の穴を集める。どれも疑いの候補で、採点ではない（手順 3 の手がかり）。

- rules_uncovered：paths 付きの規則が狙う拡張子のファイルのうち、どの規則の paths にも入らないもの
- deny_gaps：permissions.deny で片方だけ止めている操作の組（apply と destroy など）と、PowerShell ツール
- lockfile_flags：依存の導入で lock ファイルを守らせる指定（--locked・--frozen-lockfile・npm ci）が無い行
- ci_actions：GitHub Actions のコミット SHA で固定していない uses・permissions の無いワークフロー・
  timeout-minutes の無いジョブ・pull_request_target
- mcp_unpinned：.mcp.json でバージョンを固定せずに起動するサーバー（npx -y pkg・uvx pkg・:latest のイメージ）
- secret_allowlist：秘密情報のスキャナーが、ファイルやフォルダごと検査から外している指定
"""
from __future__ import annotations

import json
import os
import re

from .fsutil import Repo, glob_match, line_no, match_any, text_of

MAX_EXAMPLES = 10

# 片方を止めたら、もう片方も止めないと同じ結果に届く組
DENY_PAIRS = [
    ("terraform apply", ["terraform destroy", "terraform state", "terraform import"]),
    ("tofu apply", ["tofu destroy", "tofu state"]),
    ("kubectl apply", ["kubectl delete"]),
    ("helm install", ["helm uninstall", "helm upgrade"]),
    ("dbt run", ["dbt build", "dbt seed", "dbt snapshot"]),
    ("git push --force", ["git push -f"]),
    ("aws s3 cp", ["aws s3 rm", "aws s3 sync"]),
]

# (正規表現, lock を守らせる指定の正規表現, 説明)
INSTALL_RULES = [
    (re.compile(r"\buv sync\b"), re.compile(r"--locked|--frozen"), "uv sync に --locked も --frozen も無い"),
    (re.compile(r"\bpnpm (?:install|i)\b"), re.compile(r"--frozen-lockfile"), "pnpm install に --frozen-lockfile が無い（CI では既定で有効）"),
    (re.compile(r"\bnpm (?:install|i)\b(?!\s+-g)"), re.compile(r"$^"), "npm install を使っている（lock を守らせるなら npm ci）"),
    (re.compile(r"\byarn(?: install)?\s*$"), re.compile(r"--immutable|--frozen-lockfile"), "yarn install に --immutable が無い"),
    (re.compile(r"\bpoetry lock\b"), re.compile(r"--check|--no-update"), "poetry lock で lock を書き換えうる"),
    (re.compile(r"\bbundle install\b"), re.compile(r"--frozen|--deployment|BUNDLE_FROZEN"), "bundle install に --frozen が無い"),
    (re.compile(r"\bcargo (?:build|test|install)\b"), re.compile(r"--locked|--frozen"), "cargo に --locked が無い"),
]
INSTALL_FILES = ["Taskfile.yml", "Taskfile.yaml", "Makefile", "justfile", "**/Taskfile.yml", ".github/workflows/*.yml",
                 ".github/workflows/*.yaml", ".gitlab-ci.yml", "package.json", "scripts/*.sh", ".devcontainer/*.json",
                 ".github/workflows/copilot-setup-steps.yml"]

# TOML の文字列：'''…''' と """…""" を先に試し、次に 1 行の '…' と "…"
TOML_STR_RE = re.compile(r"'{3}(.+?)'{3}|\"{3}(.+?)\"{3}|'([^'\n]*)'|\"([^\"\n]*)\"", re.S)
USES_RE = re.compile(r"^\s*-?\s*uses:\s*['\"]?([^'\"\s#]+)", re.M)
SHA_RE = re.compile(r"@[0-9a-f]{40}$")


def _ext(pat: str) -> set[str]:
    m = re.search(r"\*\.(\{[^}]+\}|[\w]+)$", pat)
    if not m:
        return set()
    body = m.group(1)
    return {"." + e for e in body.strip("{}").split(",")} if body.startswith("{") else {"." + body}


def rules_uncovered(repo: Repo, inv: dict) -> list[dict]:
    rules = [r for r in inv.get("claude_rules", []) if r.get("paths")]
    if not rules:
        return []
    by_ext: dict[str, list[str]] = {}
    for r in rules:
        for p in r["paths"]:
            for e in _ext(p):
                by_ext.setdefault(e, []).extend(r["paths"])
    out = []
    for e, pats in sorted(by_ext.items()):
        files = [f for f in repo.files if f.endswith(e)]
        miss = [f for f in files if not any(glob_match(p, f) for p in pats)]
        if miss:
            out.append({"ext": e, "files": len(files), "uncovered": len(miss), "examples": miss[:MAX_EXAMPLES],
                        "paths": sorted(set(pats))})
    return out


def _settings_env(repo: Repo) -> dict:
    env = {}
    for f in (".claude/settings.json", ".claude/settings.local.json"):
        if f in repo.files:
            try:
                d = json.loads(text_of(repo, f))
            except json.JSONDecodeError:
                continue
            if isinstance(d, dict) and isinstance(d.get("env"), dict):
                env.update(d["env"])
    return env


def deny_gaps(repo: Repo, inv: dict) -> dict:
    deny = [d for s in inv.get("claude_settings", {}).values() for d in s.get("deny", [])]
    text = " ".join(deny).lower()
    pairs = []
    for head, others in DENY_PAIRS:
        if head.lower() in text:
            missing = [o for o in others if o.lower() not in text]
            if missing:
                pairs.append({"denied": head, "not_denied": missing})
    bash_scoped = [d for d in deny if d.startswith("Bash(")]
    ps_rules = [d for d in deny if d.startswith("PowerShell")]
    env = _settings_env(repo)
    ps_forced = str(env.get("CLAUDE_CODE_USE_POWERSHELL_TOOL", "")).strip() in ("1", "true")
    powershell = None
    if bash_scoped and not ps_rules:
        # Windows で Git Bash があると、Bash の deny があればセッションの PowerShell ツールは無効になる。
        # CLAUDE_CODE_USE_POWERSHELL_TOOL=1 で有効にしたときだけ、PowerShell(...) の deny が別に要る
        powershell = ("PowerShell ツールを CLAUDE_CODE_USE_POWERSHELL_TOOL=1 で有効にしているのに、PowerShell(...) の deny が無い"
                      if ps_forced else
                      "Bash(...) の deny だけ。Windows で Git Bash があれば PowerShell ツールは無効になるので通常は問題ない")
    return {"pairs": pairs, "powershell": powershell, "powershell_forced": ps_forced}


def lockfile_flags(repo: Repo) -> list[dict]:
    out = []
    for f in match_any(repo, INSTALL_FILES):
        text = text_of(repo, f)
        for i, line in enumerate(text.splitlines(), 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            for cmd, ok, why in INSTALL_RULES:
                if cmd.search(s) and not ok.search(s):
                    out.append({"file": f, "line": i, "text": s[:160], "why": why})
                    break
    return out[:MAX_EXAMPLES * 3]


def ci_actions(repo: Repo) -> dict:
    wfs = match_any(repo, [".github/workflows/*.yml", ".github/workflows/*.yaml"])
    unpinned, no_perms, no_timeout, prt = [], [], [], []
    for f in wfs:
        text = text_of(repo, f)
        for m in USES_RE.finditer(text):
            ref = m.group(1)
            if ref.startswith(("./", "docker://")) or "@" not in ref:
                continue
            if not SHA_RE.search(ref):
                unpinned.append({"file": f, "line": line_no(text, m.start(1)), "uses": ref})
        if not re.search(r"^permissions\s*:", text, re.M):
            no_perms.append(f)
        if re.search(r"^\s*pull_request_target\s*:|on:\s*\[?[^\n]*pull_request_target", text, re.M):
            prt.append(f)
        jobs = re.search(r"^jobs\s*:\s*\n(.*)", text, re.M | re.S)
        if jobs:
            body = jobs.group(1)
            # 2 字下げのキーをジョブとみなす
            for jm in re.finditer(r"^  ([\w-]+)\s*:\s*\n((?:    .*\n|\s*\n)*)", body, re.M):
                if "timeout-minutes" not in jm.group(2) and "uses:" not in jm.group(2).split("steps:")[0]:
                    no_timeout.append(f"{f}#{jm.group(1)}")
    return {"workflows": len(wfs), "unpinned_uses": unpinned[:MAX_EXAMPLES * 2], "unpinned_count": len(unpinned),
            "no_top_level_permissions": no_perms, "jobs_without_timeout": no_timeout[:MAX_EXAMPLES * 2],
            "pull_request_target": prt}


def mcp_unpinned(repo: Repo) -> list[dict]:
    if ".mcp.json" not in repo.files:
        return []
    raw = text_of(repo, ".mcp.json")
    try:
        servers = (json.loads(raw) or {}).get("mcpServers", {})
    except (json.JSONDecodeError, AttributeError):
        return [{"server": "?", "why": ".mcp.json を JSON として読めない"}]
    out = []
    for name, s in servers.items():
        if not isinstance(s, dict):
            continue
        cmd, args = s.get("command", ""), [str(a) for a in s.get("args", [])]
        pkgs = [a for a in args if not a.startswith("-")]
        base = os.path.basename(str(cmd)).lower()
        if base in ("npx", "npx.cmd", "bunx", "pnpm", "uvx", "pipx") and pkgs:
            pkg = pkgs[1] if base == "pnpm" and len(pkgs) > 1 else pkgs[0]
            if base in ("uvx", "pipx"):
                pinned = "==" in pkg or "@" in pkg
            else:
                pinned = bool(re.search(r".@\d", pkg))
            if not pinned:
                out.append({"server": name, "command": " ".join([cmd, *args])[:160], "why": "バージョンを固定していない"})
        if base == "docker":
            img = next((a for a in args if ":" in a or "/" in a and not a.startswith("-")), "")
            if img and ("@sha256:" not in img) and (img.endswith(":latest") or ":" not in img.rsplit("/", 1)[-1]):
                out.append({"server": name, "command": " ".join([cmd, *args])[:160], "why": "イメージが latest かバージョンなし"})
        for k, v in (s.get("env") or {}).items():
            if isinstance(v, str) and len(v) >= 20 and not v.startswith("${") and re.search(r"(?i)key|token|secret", k):
                out.append({"server": name, "command": k, "why": "env に秘密情報らしい値を直接書いている"})
    return out


def secret_allowlist(repo: Repo) -> list[dict]:
    out = []
    for f in match_any(repo, [".gitleaks.toml", "gitleaks.toml", ".gitleaksignore", ".secrets.baseline",
                              ".trufflehogignore"]):
        text = text_of(repo, f)
        if f.endswith(".toml"):
            for m in re.finditer(r"paths\s*=\s*\[([^\]]*)\]", text, re.S):
                for pm in TOML_STR_RE.finditer(m.group(1)):
                    val = next(g for g in pm.groups() if g is not None)
                    out.append({"file": f, "line": line_no(text, m.start(1) + pm.start()), "path": val})
        else:
            for i, line in enumerate(text.splitlines(), 1):
                if line.strip() and not line.startswith("#"):
                    out.append({"file": f, "line": i, "path": line.strip()[:120]})
    return out[:MAX_EXAMPLES * 2]


def analyze(repo: Repo, inv: dict) -> dict:
    return {
        "rules_uncovered": rules_uncovered(repo, inv),
        "deny_gaps": deny_gaps(repo, inv),
        "lockfile_flags": lockfile_flags(repo),
        "ci_actions": ci_actions(repo),
        "mcp_unpinned": mcp_unpinned(repo),
        "secret_allowlist": secret_allowlist(repo),
    }
