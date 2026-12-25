"""④自動検査：ゲートが実際に呼ばれるか、CI が動きうるか、hooks の代わりがあるかを調べる。"""
from __future__ import annotations

import json
import os
import platform
import re
import subprocess
from pathlib import Path

from .fsutil import Repo, glob_match, is_text, match_any, text_of

RUNNER_GLOBS = [
    ".github/workflows/*.yml", ".github/workflows/*.yaml", ".gitlab-ci.yml", ".gitlab/ci/*.yml",
    "buildspec*.yml", "**/buildspec*.yml", "azure-pipelines.yml", "Jenkinsfile", ".circleci/config.yml",
    "bitbucket-pipelines.yml", "Makefile", "makefile", "**/Makefile", "Taskfile.yml", "Taskfile.yaml",
    "justfile", "Justfile", "package.json", "**/package.json", "noxfile.py", "tox.ini",
    ".pre-commit-config.yaml", "lefthook.yml", "lefthook.yaml", ".husky/*", ".githooks/*",
    "**/run_all.sh", "**/run_all.py", "**/run-all.sh",
    "turbo.json", "nx.json", "**/project.json", "pom.xml", "build.gradle", "build.gradle.kts",
    "settings.gradle", "settings.gradle.kts", "Directory.Build.props", "mise.toml", ".mise.toml",
    "deno.json", "deno.jsonc", "composer.json", "Rakefile", "Earthfile", "MODULE.bazel",
    ".cargo/config.toml", ".github/actions/**/action.yml", ".github/actions/**/action.yaml",
    "cloudbuild.yaml", "cloudbuild.yml", ".drone.yml", ".woodpecker.yml", ".woodpecker/*.yml",
    ".buildkite/pipeline.yml", ".tekton/*.yaml",
]
CI_GLOBS = {
    "github": [".github/workflows/*.yml", ".github/workflows/*.yaml"],
    "gitlab": [".gitlab-ci.yml"],
    "aws-codebuild": ["buildspec*.yml", "**/buildspec*.yml"],
    "azure": ["azure-pipelines.yml"],
    "jenkins": ["Jenkinsfile"],
    "circleci": [".circleci/config.yml"],
    "bitbucket": ["bitbucket-pipelines.yml"],
    "gcp-cloudbuild": ["cloudbuild.yaml", "cloudbuild.yml"],
    "drone": [".drone.yml"],
    "woodpecker": [".woodpecker.yml", ".woodpecker/*.yml"],
    "buildkite": [".buildkite/pipeline.yml"],
    "tekton": [".tekton/*.yaml"],
}
# 既定のフォルダの外にあるゲートも対象に含める：check_*/verify_* のような名前のスクリプト（テスト・vendor・例は除く）
LOOSE_GATE_RE = re.compile(r"^(check|verify|lint|validate|guard|enforce)[-_][\w.-]+\.(py|sh|js|mjs|ts|ps1|rb|go)$", re.I)
LOOSE_GATE_DIRS = ("hack/", ".github/scripts/", "scripts/", "tools/", "ci/", "bin/")
NOT_GATE_DIR_RE = re.compile(r"(^|/)(tests?|testdata|fixtures|examples?|vendor|third_party|node_modules)/")
TARGET_GATE_RE = re.compile(r"^(check|verify|lint|test|tests|fmt|format|fmt-check|format-check|typecheck|type-check|"
                            r"validate|ci|precommit|pre-commit|all|qa|quality)([:_-].*)?$", re.I)
DONE_CMD_RE = re.compile(
    r"(?<![\w/-])((?:make|task|just|npm run|pnpm(?: run)?|yarn|bun (?:run|test)|turbo(?: run)?|nx(?: run-many)?|"
    r"mvn|\./mvnw|gradle|\./gradlew|cargo|dotnet|go (?:test|vet)|uv run|poetry run|pytest|tox|nox|"
    r"bazel (?:test|build)|mise run|deno task|rake|composer)\b[^`\n|]{0,60})")
GATE_NAME_RE = re.compile(r"(check|verify|lint|validate|audit|guard|gate|ensure|enforce|run_all|run-all)", re.I)
GATE_SUFFIXES =(".py", ".sh", ".js", ".mjs", ".ts", ".ps1", ".yml", ".yaml", ".toml", ".rb", ".go")
FIX_WORDS = re.compile(r"(Do:|Fix:|How to fix|修正|直し方|直す|代わりに|instead|Instead|See |参照|→|use `|使う|してください)")
MANAGED_PATHS = {
    "Windows": [r"C:\Program Files\ClaudeCode\managed-settings.json", r"C:\ProgramData\ClaudeCode\managed-settings.json"],
    "Darwin": ["/Library/Application Support/ClaudeCode/managed-settings.json"],
    "Linux": ["/etc/claude-code/managed-settings.json"],
}


def _git(repo: Repo, *args: str) -> str:
    try:
        r = subprocess.run(["git", "-C", str(repo.root), *args], capture_output=True, text=True,
                           timeout=15, encoding="utf-8", errors="replace")
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _targets(repo: Repo) -> dict[str, list[str]]:
    """タスクランナーのターゲット名（make・just・task・npm scripts・turbo）を集める。"""
    out: dict[str, list[str]] = {}
    for f in repo.files:
        name = f.rsplit("/", 1)[-1]
        if f.count("/") > 2:
            continue
        text = text_of(repo, f) or ""
        names: list[str] = []
        if name in ("Makefile", "makefile", "GNUmakefile"):
            names = re.findall(r"^([A-Za-z0-9_.\-/]+)\s*:(?!=)", text, re.M)
        elif name in ("justfile", "Justfile"):
            names = [n for n in re.findall(r"^@?([A-Za-z0-9_-]+)[^\n:=]*:(?!=)", text, re.M) if n not in ("set", "export", "alias")]
        elif name in ("Taskfile.yml", "Taskfile.yaml"):
            m = re.search(r"^tasks:\s*\n((?:[ \t]+.*\n|\s*\n)*)", text, re.M)
            names = re.findall(r"^  ([\w:.-]+):", m.group(1), re.M) if m else []
        elif name == "package.json" or name == "turbo.json":
            try:
                data = json.loads(text)
                names = list((data.get("scripts") or data.get("tasks") or data.get("pipeline") or {}).keys())
            except (json.JSONDecodeError, AttributeError):
                names = []
        if names:
            out[f] = sorted(set(n for n in names if not n.startswith(".")))
    return out


def _done_command(repo: Repo, inv: dict, runners: list[str], targets: dict[str, list[str]]) -> dict:
    """エントリーポイントの文書が実行を指示しているコマンドを集め、定義と CI での実行を確かめる。"""
    docs = [f for f in repo.files if f.rsplit("/", 1)[-1] in ("AGENTS.md", "CLAUDE.md", "CONTRIBUTING.md",
            "copilot-instructions.md") and f.count("/") <= 2]
    ci_text = "\n".join(text_of(repo, r) for r in runners if r.startswith((".github/", ".gitlab", ".circleci",
                        "buildspec", "azure-pipelines", "Jenkinsfile", "bitbucket", "cloudbuild", ".drone",
                        ".woodpecker", ".buildkite", ".tekton")) or "/buildspec" in r)
    all_targets = {t for ts in targets.values() for t in ts}
    cands = []
    for d in docs:
        text = text_of(repo, d) or ""
        # コマンドはコードの部分（`...` と ``` のブロック）だけから集める。本文の英語に紛れた make などを集めない
        code = "\n".join(re.findall(r"(?ms)^```[^\n]*\n(.*?)^```", text) + re.findall(r"`([^`\n]+)`", text))
        for m in DONE_CMD_RE.finditer(code):
            cmd = re.sub(r"\s+#.*$", "", m.group(1)).strip()  # 行の末尾のシェルのコメントを外す
            if not cmd.endswith("/..."):  # go test ./... の ... は句読点ではない
                cmd = cmd.rstrip(".,;:）)")
            parts = cmd.split()
            tgt = parts[-1] if len(parts) >= 2 else ""
            builtin = parts[:2] == ["bun", "test"]  # bun に組み込みのテスト。package.json のスクリプトではない
            pos = text.find(cmd)
            if builtin:
                tgt = "bun test"
            cands.append({"cmd": cmd, "doc": f"{d}:{text.count(chr(10), 0, pos) + 1 if pos >= 0 else '?'}",
                          "target_defined": tgt in all_targets if parts[0] in ("make", "task", "just", "npm", "pnpm",
                                                                                "yarn", "bun", "turbo", "mise", "deno") and not builtin else None,
                          "in_ci": bool(tgt) and tgt in ci_text})
    seen, uniq = set(), []
    for c in cands:
        if c["cmd"] not in seen:
            seen.add(c["cmd"])
            uniq.append(c)
    gate_targets = {f: [t for t in ts if TARGET_GATE_RE.match(t)] for f, ts in targets.items()}
    return {"from_entry_docs": uniq[:30], "entry_docs": docs,
            "gate_like_targets": {f: ts for f, ts in gate_targets.items() if ts},
            "note": "エントリーポイントの文書が指示するコマンドが 1 つにまとまり、ランナーに定義され、CI でも実行されているかを見る。"
                    "名前が verify でなくてもよい（make test・mvn verify・cargo test などが完了の定義になっていることも多い）"}


def _gate_files(repo: Repo, cfg: dict) -> list[str]:
    out = []
    for f in repo.files:
        name = f.rsplit("/", 1)[-1]
        if LOOSE_GATE_RE.match(name) and not NOT_GATE_DIR_RE.search(f) and \
                (f.startswith(LOOSE_GATE_DIRS) or "/" not in f):
            out.append(f)
    for d in cfg["gates"]["dirs"]:
        prefix = d.rstrip("/") + "/"
        for f in repo.files:
            name = f.rsplit("/", 1)[-1]
            # 実行して合否を返すものだけをゲートとみなす。例外リストの YAML や共通の部品は除く
            if f.startswith(prefix) and f.endswith(GATE_SUFFIXES) and "/tests/" not in f[len(prefix):] \
                    and "/__pycache__/" not in f and not name.startswith(("test_", "_", "conftest")) \
                    and GATE_NAME_RE.search(name) and not name.endswith((".yml", ".yaml", ".toml")) \
                    or (f.startswith(prefix) and name.endswith((".yml", ".yaml")) and "semgrep" in f):
                out.append(f)
    return sorted(set(out))


def analyze(repo: Repo, inv: dict, cfg: dict, occurrences: dict) -> dict:
    out: dict = {}
    runners = match_any(repo, RUNNER_GLOBS)
    out["runners"] = runners
    targets = _targets(repo)
    out["task_targets"] = targets
    out["done_command"] = _done_command(repo, inv, runners, targets)

    # ゲートが呼ばれているか（ランナーから到達できるか。ゲートが別のゲートを呼ぶ場合も追う）
    gates = _gate_files(repo, cfg)
    # 名前に関係なく、pre-commit・CI・タスクランナーが実行しているリポジトリ内のスクリプトもゲートとみなす
    code_files = {f for f in repo.files if f.endswith((".py", ".sh", ".js", ".mjs", ".ts", ".ps1", ".rb"))
                  and not NOT_GATE_DIR_RE.search(f)}
    invoked = set()
    for r in runners:
        t = text_of(repo, r) or ""
        for m in re.finditer(r"(?<![\w/.-])(?:\./)?((?:[\w.-]+/)+[\w.-]+\.(?:py|sh|js|mjs|ts|ps1|rb))(?![\w])", t):
            if m.group(1) in code_files:
                invoked.add(m.group(1))
    gates = sorted(set(gates) | invoked)
    reached_from: dict[str, list[str]] = {}
    frontier = list(runners)
    scanned = set()
    while frontier:
        src = frontier.pop()
        if src in scanned:
            continue
        scanned.add(src)
        text = text_of(repo, src)
        if not text:
            continue
        for g in gates:
            if g == src or g in reached_from and src in reached_from[g]:
                continue
            base = g.rsplit("/", 1)[-1]
            stem = base.rsplit(".", 1)[0]
            gdir = g.rsplit("/", 1)[0]
            hit = (g in text or base in text
                   or re.search(r"(?<![\w-])" + re.escape(stem) + r"(?![\w-])", text) is not None
                   # `for f in scripts/checks/*.py` のような一括実行。CI のパス条件（`scripts/checks/**`）は除く
                   or re.search(r"(for|ls|find|glob)[^\n]*" + re.escape(gdir) + r"/\*\.\w+", text) is not None)
            if hit:
                reached_from.setdefault(g, []).append(src)
                # 先をたどるのは、ほかの検査を束ねて実行するもの（シェル・YAML・まとめ役の名前）だけ。
                # Python のゲートが表やコメントでほかのゲート名に触れていても、実行しているとは限らない。
                if g not in scanned and (g.endswith((".sh", ".yml", ".yaml", ".ps1"))
                                         or re.search(r"(run_all|run-all|all_checks|verify|gate)", base)):
                    frontier.append(g)
    # ランナーから呼ばれていなくても、テストから import・実行されていれば、テスト経由で CI で実行されている可能性がある
    unref = [g for g in gates if g not in reached_from]
    test_files = [f for f in repo.files if ("/tests/" in f or f.rsplit("/", 1)[-1].startswith("test_"))
                  and f.endswith((".py", ".ts", ".js", ".sh"))]
    via_tests = {}
    for g in unref:
        stem = g.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        users = [t for t in test_files if stem in (text_of(repo, t) or "")]
        if users:
            via_tests[g] = users[:3]
    out["gates"] = {
        "dirs": cfg["gates"]["dirs"],
        "total": len(gates),
        "referenced": {g: sorted(set(v))[:5] for g, v in sorted(reached_from.items())},
        "referenced_via_tests_only": via_tests,
        "unreferenced": [g for g in unref if g not in via_tests],
        "note": "unreferenced は、ランナーからもテストからも名前が見つからないもの。別名や動的な呼び出しが無いかを開いて確かめる",
    }

    # 失敗メッセージに直し方があるか（ソースの文字列から推定）
    with_fix = [g for g in gates if FIX_WORDS.search(text_of(repo, g) or "")]
    out["fix_messages"] = {"gates": len(gates), "with_fix_words": len(with_fix),
                           "ratio": round(len(with_fix) / len(gates), 2) if gates else None,
                           "without": [g for g in gates if g not in with_fix][:50]}

    # CI とリモートの整合
    remotes = _git(repo, "remote", "-v")
    remote_hosts = sorted({m.group(1) for m in re.finditer(r"(github\.com|gitlab\.[\w.]+|git-codecommit\.[\w.-]+|dev\.azure\.com|bitbucket\.org)", remotes)})
    ci = {}
    for kind, globs in CI_GLOBS.items():
        hits = match_any(repo, globs)
        if hits:
            ci[kind] = hits
    mismatch = []
    if "github" in ci and remote_hosts and not any("github" in h for h in remote_hosts):
        mismatch.append("GitHub Actions の定義があるが、リモートに github.com が無い")
    if "gitlab" in ci and remote_hosts and not any("gitlab" in h for h in remote_hosts):
        mismatch.append("GitLab CI の定義があるが、リモートに GitLab が無い")
    unknown_hosts = bool(remotes) and not remote_hosts
    if unknown_hosts and ci:
        mismatch.append("リモートのホストを判別できない（自前の GitLab・Gitea・SSH の別名など）。CI の定義が実際に動くかは不明")
    out["ci"] = {"definitions": ci, "remote_hosts": remote_hosts, "platform_mismatch": mismatch,
                 "no_remote": not remotes, "remote_unknown": unknown_hosts}

    # git hooks がこの手元でインストールされているか
    hooks_path = _git(repo, "config", "--get", "core.hooksPath")
    # worktree では --git-dir が worktree 専用のフォルダを指すが、hooks は共有のフォルダにある
    git_dir = _git(repo, "rev-parse", "--git-common-dir") or _git(repo, "rev-parse", "--git-dir")
    gh: dict = {"core_hooks_path": hooks_path or None, "defined": [], "installed": {}}
    if ".pre-commit-config.yaml" in repo.files:
        gh["defined"].append("pre-commit")
        pc = text_of(repo, ".pre-commit-config.yaml") or ""
        m = re.search(r"default_install_hook_types\s*:\s*\[([^\]]*)\]", pc)
        types = [t.strip().strip("'\"") for t in m.group(1).split(",") if t.strip()] if m else ["pre-commit"]
        gh["pre_commit_hook_types"] = types
        # フックごとの stages。古い名前（commit・push）は今の名前に読み替える
        old = {"commit": "pre-commit", "push": "pre-push", "merge-commit": "pre-merge-commit"}
        staged = set()
        for sm in re.finditer(r"(?<![\w-])stages\s*:\s*\[([^\]]*)\]", pc):
            staged |= {old.get(s.strip().strip("'\""), s.strip().strip("'\""))
                       for s in sm.group(1).split(",") if s.strip()}
        staged.discard("manual")
        gh["pre_commit_stages"] = sorted(staged)
        # stages にあるのに default_install_hook_types に無い種類は、`pre-commit install -t` を
        # 別に実行しない限り動かない
        gh["pre_commit_stages_not_installed_by_default"] = sorted(staged - set(types))
        per_type = {}
        for t in sorted(set(types) | staged):
            hook = Path(repo.root, git_dir or ".git", "hooks", t)
            per_type[t] = hook.is_file() and "pre-commit" in hook.read_text(errors="ignore")
        gh["pre_commit_installed_types"] = per_type
        gh["installed"]["pre-commit"] = per_type.get("pre-commit", False)
    # scripts/pre-commit のような置き場所と、package.json の install-hooks などでの導入
    loose_hooks = [f for f in repo.files if f.rsplit("/", 1)[-1] in ("pre-commit", "commit-msg", "pre-push")
                   and not f.startswith((".githooks/", ".husky/", ".git/"))]
    if loose_hooks:
        gh["defined"].append("scripts")
        gh["loose_hook_files"] = loose_hooks[:10]
        pkg = text_of(repo, "package.json") or ""
        gh["install_command"] = bool(re.search(r'"(install-hooks|prepare|postinstall)"\s*:\s*"[^"]*(hook|husky|cp |ln )', pkg))
    for name, prefix in (("githooks", ".githooks/"), ("husky", ".husky/")):
        if any(f.startswith(prefix) for f in repo.files):
            gh["defined"].append(name)
            hp = hooks_path.replace("\\", "/").rstrip("/")
            # husky v9 は core.hooksPath を .husky/_ にする
            dirs = {prefix.rstrip("/"), prefix + "_"}
            gh["installed"][name] = bool(hp) and any(hp == d or hp.endswith("/" + d) for d in dirs)
    if any(f in repo.files for f in ("lefthook.yml", "lefthook.yaml")):
        gh["defined"].append("lefthook")
        hook = Path(repo.root, git_dir or ".git", "hooks", "pre-commit")
        gh["installed"]["lefthook"] = hook.is_file() and "lefthook" in hook.read_text(errors="ignore")
    out["git_hooks"] = gh

    # Claude Code の設定と、hooks が無効な環境か
    managed = {"found": None, "allowManagedHooksOnly": None, "disableAllHooks": None}
    # サーバーから配られる管理設定は、ユーザーの設定フォルダの remote-settings.json に保存される
    cfg_dir = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    candidates = [*MANAGED_PATHS.get(platform.system(), []), str(cfg_dir / "remote-settings.json")]
    found = []
    for p in candidates:
        if not os.path.isfile(p):
            continue
        found.append(p)
        try:
            data = json.loads(Path(p).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for k in ("allowManagedHooksOnly", "disableAllHooks"):
            if data.get(k):
                managed[k] = data[k]
            elif managed[k] is None and k in data:
                managed[k] = data[k]
    if found:
        managed["found"] = "・".join(found)
    # disableAllHooks は管理設定に限らず、リポジトリの設定ファイルにも書ける
    repo_disable = None
    for sf in (".claude/settings.json", ".claude/settings.local.json"):
        raw = text_of(repo, sf)
        if not raw:
            continue
        try:
            if json.loads(raw).get("disableAllHooks") is True:
                repo_disable = sf
                break
        except (json.JSONDecodeError, AttributeError):
            pass
    managed["repo_disableAllHooks"] = repo_disable
    declared = cfg.get("hooks_blocked")
    if declared is not None:
        blocked = bool(declared)
        basis = "harness-audit.toml の hooks_blocked"
    elif repo_disable:
        blocked = True
        basis = f"{repo_disable} の disableAllHooks"
    elif managed["found"]:
        blocked = bool(managed["allowManagedHooksOnly"] or managed["disableAllHooks"])
        basis = managed["found"]
    else:
        blocked = None
        basis = "手元に管理設定ファイルが無い（サーバー側で管理されている可能性があり、不明）"
    hook_rows = []
    runner_text = "\n".join(text_of(repo, r) for r in runners)
    for f, s in inv["claude_settings"].items():
        for h in s["hooks"]:
            scripts = re.findall(r"[\w./\\-]+\.(?:py|sh|js|ps1|mjs|ts)", h["command"])
            covered = [sc for sc in scripts if sc.replace("\\", "/").rsplit("/", 1)[-1] in runner_text]
            hook_rows.append({**h, "settings": f, "scripts": scripts,
                              "also_run_outside_hooks": bool(covered)})
    deny = [d for s in inv["claude_settings"].values() for d in s["deny"]]
    out["claude_settings"] = {
        "hooks_blocked": blocked, "hooks_blocked_basis": basis, "managed": managed,
        "hooks": hook_rows,
        "hook_only": [h for h in hook_rows if not h["also_run_outside_hooks"]],
        "deny": deny, "deny_count": len(deny),
        "ask_count": sum(len(s["ask"]) for s in inv["claude_settings"].values()),
    }

    # 必須の規則のうち、ゲート・CI・台帳の `sensor` 欄で ID が出てくるものの割合（推定）
    enforce_files = set(gates) | set(runners)
    registry = match_any(repo, ["**/rules.yaml", "**/rules.yml", "**/RULE_GATE_MAP.md"])
    must = []
    must_ids = inv.get("_must_ids", [])
    for rid in must_ids:
        locs = occurrences.get(rid, [])
        files = {o.rsplit(":", 1)[0] for o in locs}
        in_gate = any(f in enforce_files for f in files)
        if not in_gate:
            # ゲートのソースに ID が書かれているか（文書以外は occurrences に入らないので直接探す）
            for g in gates:
                if rid in (text_of(repo, g) or ""):
                    in_gate = True
                    break
        in_registry = any(rid in (text_of(repo, r) or "") for r in registry)
        must.append({"id": rid, "gate": in_gate, "registry": in_registry})
    covered = [m for m in must if m["gate"]]
    out["must_coverage"] = {
        "must_total": len(must), "with_gate_reference": len(covered),
        "ratio": round(len(covered) / len(must), 2) if must else None,
        "without_gate": [m["id"] for m in must if not m["gate"]][:200],
        "note": "ID がゲートのソースか CI に書かれているかの推定。実際に検査しているかは開いて確かめる",
    }
    return out
