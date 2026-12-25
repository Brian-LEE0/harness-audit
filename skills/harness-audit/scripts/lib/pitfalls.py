"""見落としやすい設定の穴を集める。どれも疑いの候補で、採点ではない（手順 3 の手がかり）。

- rules_uncovered：paths 付きの規則が狙う拡張子のファイルのうち、どの規則の paths にも入らないもの
- deny_gaps：permissions.deny で片方だけ止めている操作の組（apply と destroy など）と、PowerShell ツール
- lockfile_flags：依存の導入で lock ファイルを守らせる指定（--locked・--frozen-lockfile・npm ci）が無い行
- ci_actions：GitHub Actions のコミット SHA で固定していない uses・permissions の無いワークフロー・
  timeout-minutes の無いジョブ・pull_request_target
- mcp_unpinned：.mcp.json でバージョンを固定せずに起動するサーバー（npx -y pkg・uvx pkg・:latest のイメージ）
- secret_allowlist：秘密情報のスキャナーが、ファイルやフォルダごと検査から外している指定
- version_mismatch：Python・Node のバージョンが、ファイルによって違う値で書かれているもの
  （.python-version と requires-python と ruff の target-version など）
- hook_input_mismatch：check-json がコメント入りの JSON を、--unsafe の無い check-yaml が独自のタグを失敗にする組み合わせ
- linter_rule_refs：規則の文書が検査として挙げる ruff の規則が、設定で有効でない・設定が足りない
  （banned-api の無い TID251 など）・文書の一覧と select が違うもの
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
    (re.compile(r"\bbun (?:install|i)\b(?!\s+-g)"), re.compile(r"--frozen-lockfile"), "bun install に --frozen-lockfile が無い（bun ci でもよい）"),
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
                      "Bash(...) の deny だけで、PowerShell(...) の deny が無い。PowerShell ツールが使えるセッションでは、同じ操作を止めない。"
                      "利用者の環境で PowerShell ツールが使えるか（Windows・CLAUDE_CODE_USE_POWERSHELL_TOOL・セッションのツールの一覧）を確かめる")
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
            "jobs_without_timeout_count": len(no_timeout),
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


def _minor(v: str) -> str | None:
    m = re.search(r"(\d+)\.(\d+)", v) or re.match(r"py(\d)(\d+)$", v.strip())
    return f"{m.group(1)}.{m.group(2)}" if m else None


def version_mismatch(repo: Repo) -> list[dict]:
    """同じランタイムのバージョンが、ファイルによって違う値で書かれているもの。"""
    found: dict[str, list[dict]] = {"python": [], "node": []}

    def add(kind: str, f: str, line: int, raw: str, ver: str | None) -> None:
        if ver:
            found[kind].append({"file": f, "line": line, "value": raw.strip(), "version": ver})

    for f in match_any(repo, [".python-version", "**/.python-version"]):
        text = text_of(repo, f)
        first = (text or "").strip().splitlines()[:1]
        if first:
            add("python", f, 1, first[0], _minor(first[0]))
    for f in match_any(repo, ["pyproject.toml", "**/pyproject.toml", "ruff.toml", ".ruff.toml", "mypy.ini", "setup.cfg"]):
        text = text_of(repo, f) or ""
        for key in ("requires-python", "target-version", "python_version"):
            for m in re.finditer(rf"^\s*{key}\s*=\s*['\"]?([^'\"\n]+)", text, re.M):
                add("python", f, line_no(text, m.start()), f"{key} = {m.group(1)}", _minor(m.group(1)))
    for f in match_any(repo, [".nvmrc", ".node-version", "**/.nvmrc"]):
        first = (text_of(repo, f) or "").strip().splitlines()[:1]
        if first and re.search(r"\d+", first[0]):
            found["node"].append({"file": f, "line": 1, "value": first[0], "version": re.search(r"\d+", first[0]).group()})
    for f in match_any(repo, ["package.json", "**/package.json"]):
        text = text_of(repo, f) or ""
        m = re.search(r'"node"\s*:\s*"([^"]+)"', text)
        if m and re.search(r"\d+", m.group(1)):
            found["node"].append({"file": f, "line": line_no(text, m.start()), "value": f"engines.node {m.group(1)}",
                                  "version": re.search(r"\d+", m.group(1)).group()})
    out = []
    for kind, items in found.items():
        if len({i["version"] for i in items}) > 1:
            out.append({"runtime": kind, "values": items[:MAX_EXAMPLES]})
    return out


JSONC_HINT = re.compile(r"(^|/)(tsconfig[^/]*\.json|jsconfig\.json|devcontainer\.json|\.vscode/[^/]+\.json)$")
JSON_STRING_RE = re.compile(r'"(?:\\.|[^"\\\n])*"')
YAML_TAG_RE = re.compile(r"!(reference|Ref|GetAtt|Sub|If|Join|Select|ImportValue|Base64|FindInMap|Equals)\b")


def hook_input_mismatch(repo: Repo) -> list[dict]:
    """pre-commit-hooks の検査が、リポジトリにある形式のファイルを誤って失敗にする組み合わせ。"""
    hook_files = match_any(repo, [".pre-commit-config.yaml", "**/.pre-commit-config.yaml", "tools/**/*.py",
                                  "scripts/**/*.py", "**/hygiene*.py"])
    texts = {f: text_of(repo, f) or "" for f in hook_files}
    out = []

    def where(word: str) -> list[str]:
        return [f"{f}:{line_no(t, t.find(word))}" for f, t in texts.items() if word in t]

    json_hook = where("check-json") or where("check_json")
    if json_hook:
        # 文字列の中の `/*`（`Read(**/*.tfstate)` のような glob）や `//`（URL）はコメントではないので、
        # 文字列を消してから探す
        jsonc = [f for f in repo.files if f.endswith(".json") and
                 (JSONC_HINT.search(f) or re.search(r"//|/\*", JSON_STRING_RE.sub('""', text_of(repo, f) or "")))]
        if jsonc:
            out.append({"hook": "check-json", "at": json_hook[:3], "files": jsonc[:MAX_EXAMPLES],
                        "why": "コメントを含む JSON（JSONC）を厳密に読むので失敗する。exclude で外すか check-json5 を使う"})
    yaml_hook = where("check-yaml") or where("check_yaml")
    if yaml_hook and not any("--unsafe" in t for t in texts.values()):
        tagged = [f for f in repo.files if f.endswith((".yml", ".yaml")) and YAML_TAG_RE.search(text_of(repo, f) or "")]
        if tagged:
            out.append({"hook": "check-yaml", "at": yaml_hook[:3], "files": tagged[:MAX_EXAMPLES],
                        "why": "独自のタグ（GitLab の !reference・CloudFormation の !Ref など）を読めず失敗する。--unsafe が要る"})
    return out


RUFF_CITE_RE = re.compile(r"\bruff\b(?:\s+rule\s*sets?)?[\s`:]*((?:\b[A-Z]{1,5}\d{0,4}\b[\s,+/、・`]*)+)")


def _ruff_config(repo: Repo) -> tuple[str, str, list[str], list[str]] | None:
    for f in ["ruff.toml", ".ruff.toml", "pyproject.toml"]:
        if f not in repo.files:
            continue
        text = text_of(repo, f) or ""
        if f == "pyproject.toml" and "[tool.ruff" not in text:
            continue
        sel, ign = [], []
        for key, dst in (("select", sel), ("extend-select", sel), ("ignore", ign)):
            for m in re.finditer(rf"^\s*{key}\s*=\s*\[([^\]]*)\]", text, re.M | re.S):
                dst += re.findall(r"['\"]([A-Z]+\d*)['\"]", m.group(1))
        return f, text, sel, ign
    return None


TODO_DENY_RE = re.compile(r"禁止|書かない|使わない|残さない|forbid|prohibit|not allowed|don't|do not|never|no TODO",
                          re.I)


def _allows_todo_form(text: str) -> bool:
    """文書が `TODO(...)` の形を許しているか。禁止の文の中で例に挙げているだけの行は数えない。"""
    return any("TODO(" in ln and not TODO_DENY_RE.search(ln) for ln in text.splitlines())


def linter_rule_refs(repo: Repo, inv: dict) -> list[dict]:
    """規則の文書が検査として名指しする ruff の規則が、設定で有効になっているか。"""
    cfg = _ruff_config(repo)
    if not cfg:
        return []
    f_cfg, cfg_text, sel, ign = cfg

    def enabled(code: str) -> bool:
        if any(code.startswith(i) for i in ign):
            return False
        return any(code.startswith(s) for s in sel) or "ALL" in sel

    docs = [f for f in repo.files if f.endswith(".md")]
    out = []
    seen = set()
    for f in docs:
        text = text_of(repo, f) or ""
        if "ruff" not in text:
            continue
        for m in RUFF_CITE_RE.finditer(text):
            codes = re.findall(r"\b[A-Z]{1,5}\d{0,4}\b", m.group(1))
            sets = [c for c in codes if not re.search(r"\d", c)]
            if len(sets) >= 5:
                # 規則の一覧として書いた ruff の規則セットと、設定の select の差
                extra = [s for s in sel if not re.search(r"\d", s) and s not in sets]
                missing = [s for s in sets if s not in sel and "ALL" not in sel]
                if extra or missing:
                    out.append({"code": "select", "at": f"{f}:{line_no(text, m.start())}",
                                "why": f"文書の一覧と {f_cfg} の select が違う。設定にだけある {extra}・文書にだけある {missing}"})
            for code in codes:
                # 同じ規則でも文書ごとに報告する。最初の文書だけにすると、別の文書の本当の食い違いが隠れる
                if (f, code) in seen or code in {"MUST", "SHOULD", "MAY", "ID", "CI", "PR", "TS", "API"}:
                    continue
                seen.add((f, code))
                at = f"{f}:{line_no(text, m.start())}"
                if not enabled(code):
                    out.append({"code": code, "at": at, "why": f"{f_cfg} の select で有効になっていない"})
                elif code == "TID251" and "banned-api" not in cfg_text:
                    out.append({"code": code, "at": at, "why": "banned-api の設定が無いので、何も禁止しない"})
                elif code == "FIX002" and _allows_todo_form(text):
                    out.append({"code": code, "at": at,
                                "why": "FIX002 は形式を問わず TODO をすべて報告する。文書が許す `TODO(...)` も失敗になる"})
    return out[:MAX_EXAMPLES * 2]


def analyze(repo: Repo, inv: dict) -> dict:
    return {
        "version_mismatch": version_mismatch(repo),
        "hook_input_mismatch": hook_input_mismatch(repo),
        "linter_rule_refs": linter_rule_refs(repo, inv),
        "rules_uncovered": rules_uncovered(repo, inv),
        "deny_gaps": deny_gaps(repo, inv),
        "lockfile_flags": lockfile_flags(repo),
        "ci_actions": ci_actions(repo),
        "mcp_unpinned": mcp_unpinned(repo),
        "secret_allowlist": secret_allowlist(repo),
    }
