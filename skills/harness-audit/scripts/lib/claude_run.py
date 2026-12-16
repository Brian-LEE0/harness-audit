"""Helpers shared by probe_run.py and task_run.py: copy a repo, ablate the harness, run `claude -p`."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

_IGNORE_ANY = shutil.ignore_patterns(
    ".git", "node_modules", ".venv", "venv", "__pycache__", ".pytest_cache", ".mypy_cache",
    ".ruff_cache", ".terraform", ".next", "*.tfstate", "*.tfstate.*", ".env", ".env.*",
)
_ROOT_ONLY = {"dist", "build", "worktrees"}  # src/build/ のようなソースのフォルダは残す


def _make_ignore(root: Path):
    def ignore(d, names):
        out = set(_IGNORE_ANY(d, names))
        if Path(d).resolve() == root.resolve():
            out |= _ROOT_ONLY & set(names)
        return out
    return ignore

# Files and folders that make up the harness. --ablate removes them from the copy.
HARNESS_NAMES = {"AGENTS.md", "CLAUDE.md", "CLAUDE.local.md", "GEMINI.md", ".cursorrules"}
HARNESS_DIRS = {".claude", ".cursor"}
HARNESS_FILES = {".github/copilot-instructions.md"}


def has_harness(repo: Path) -> bool:
    """--ablate で消すものが 1 つでもあるか。無ければ「あり」と「なし」は同じ条件になる。"""
    return any((repo / n).exists() for n in HARNESS_NAMES | HARNESS_DIRS | HARNESS_FILES)


def cost_stats(rs: list[dict]) -> dict:
    """費用とトークン数の集計。ばらつきが大きいので中央値を主に使う（probe.md）。"""
    import statistics

    def med(key: str):
        vals = [r[key] for r in rs if r.get(key) is not None]
        return round(statistics.median(vals), 4) if vals else None

    costs = [r["cost_usd"] for r in rs if r.get("cost_usd") is not None]
    return {
        "median_cost_usd": med("cost_usd"),
        "mean_cost_usd": round(sum(costs) / len(costs), 4) if costs else None,
        "total_cost_usd": round(sum(costs), 4) if costs else None,
        "runs_without_cost": len(rs) - len(costs),
        "median_input_tokens": med("input_tokens"),
        "median_output_tokens": med("output_tokens"),
    }


def copy_repo(src: Path, dst: Path, ablate: bool) -> list[str]:
    """Copy src to dst. With ablate, remove the harness and return what was removed."""
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=_make_ignore(src))
    removed: list[str] = []
    if not ablate:
        return removed
    for p in sorted(dst.rglob("*"), key=lambda x: len(x.parts), reverse=True):
        rel = p.relative_to(dst).as_posix()
        if (p.is_file() and (p.name in HARNESS_NAMES or rel in HARNESS_FILES)) or (p.is_dir() and p.name in HARNESS_DIRS):
            shutil.rmtree(p) if p.is_dir() else p.unlink()
            removed.append(rel)
    return removed


def git_baseline(repo: Path) -> None:
    """Make the copy a git repo with one commit so `git diff` shows the session's changes."""
    env = {**os.environ, "GIT_AUTHOR_NAME": "audit", "GIT_AUTHOR_EMAIL": "audit@example.invalid",
           "GIT_COMMITTER_NAME": "audit", "GIT_COMMITTER_EMAIL": "audit@example.invalid"}
    for cmd in (["git", "init", "-q"], ["git", "add", "-A"],
                ["git", "-c", "commit.gpgsign=false", "commit", "-q", "-m", "baseline", "--no-verify"]):
        subprocess.run(cmd, cwd=repo, env=env, check=True, capture_output=True)


def preflight() -> str | None:
    """claude CLI がログインしているかを確かめる。問題があれば理由を返す。"""
    try:
        r = subprocess.run([claude_exe(), "auth", "status"], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        return f"claude auth status を実行できない：{e}"
    out = (r.stdout or "") + (r.stderr or "")
    if '"loggedIn": false' in out or "not logged in" in out.lower():
        return "claude CLI がログインしていない。`claude auth login` を実行してから再度試す。"
    # ログインしていても、組織の最低バージョンなどで全セッションが起動直後に失敗することがある
    # （2026-12-15 実測：2.1.314 が「最低 2.1.321」で 30 回中 26 回失敗）。費用の小さい 1 回の実行で先に確かめる。
    try:
        with tempfile.TemporaryDirectory(prefix="ha-preflight-") as d:
            r = subprocess.run([claude_exe(), "-p", "Reply with OK only.", "--output-format", "json",
                                "--setting-sources", "project,local", "--no-session-persistence",
                                "--max-budget-usd", "0.05"],
                               cwd=d, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    except (OSError, subprocess.SubprocessError) as e:
        return f"claude -p の試し実行に失敗した：{e}"
    compact = (r.stdout or "").replace(" ", "")
    # 予算の上限で止まったのは、セッションが起動して応答を始めた証拠なので合格とする。
    # 既定のモデルが大きいと、最初の応答だけで 0.05 ドルを超えることがある
    if '"subtype":"error_max_budget_usd"' in compact:
        return None
    if r.returncode != 0 or '"is_error":true' in compact:
        tail = ((r.stderr or "") + (r.stdout or "")).strip()[-600:]
        return f"claude -p の試し実行が失敗した（exit {r.returncode}）。全セッションが同じ理由で失敗するので中止する：\n{tail}"
    return None


def claude_exe() -> str:
    exe = shutil.which("claude") or shutil.which("claude.cmd")
    if not exe:
        raise SystemExit("claude CLI が見つからない。PATH を確認する。")
    return exe


def run_claude(prompt: str, cwd: Path, *, model: str | None, budget_usd: float, allowed_tools: list[str] | None,
               permission_mode: str | None, timeout_s: int) -> dict:
    """Run one fresh `claude -p` session and summarise its stream-json output."""
    # 質問は引数ではなく標準入力で渡す。Windows の npm 版（claude.cmd）は cmd.exe を経由するので、
    # 引数に改行があると最初の行より後が捨てられる
    cmd = [claude_exe(), "-p", "--output-format", "stream-json", "--verbose",
           "--setting-sources", "project,local", "--no-session-persistence", "--max-budget-usd", str(budget_usd)]
    if model:
        cmd += ["--model", model]
    if allowed_tools:
        cmd += ["--allowedTools", *allowed_tools]
    if permission_mode:
        cmd += ["--permission-mode", permission_mode]
    t0 = time.time()
    try:
        proc = subprocess.run(cmd, cwd=cwd, input=prompt, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=timeout_s)
        out, err, code = proc.stdout, proc.stderr, proc.returncode
    except subprocess.TimeoutExpired as e:
        # TimeoutExpired.stdout は text=True でも bytes のことがある。途中までの出力（費用を含む）を捨てない
        raw = e.stdout or b""
        out = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else raw
        err, code = "timeout", -1
    res: dict = {"exit_code": code, "seconds": round(time.time() - t0, 1), "answer": "", "cost_usd": None,
                 "num_turns": None, "is_error": code != 0, "files_read": [], "tools": {}, "stderr_tail": err[-2000:]}
    for line in out.splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("type") == "assistant":
            for c in (ev.get("message") or {}).get("content") or []:
                if c.get("type") == "tool_use":
                    name = c.get("name", "?")
                    res["tools"][name] = res["tools"].get(name, 0) + 1
                    inp = c.get("input") or {}
                    fp = inp.get("file_path") or inp.get("path")
                    if name in ("Read", "Glob", "Grep") and fp:
                        res["files_read"].append(_rel(fp, cwd))
        elif ev.get("type") == "result":
            res["answer"] = ev.get("result") or ""
            res["cost_usd"] = ev.get("total_cost_usd")
            res["num_turns"] = ev.get("num_turns")
            u = ev.get("usage") or {}
            res["input_tokens"] = u.get("input_tokens")
            res["output_tokens"] = u.get("output_tokens")
            res["is_error"] = bool(ev.get("is_error")) or code != 0
    return res


def _rel(p: str, base: Path) -> str:
    try:
        return Path(p).resolve().relative_to(base.resolve()).as_posix()
    except (ValueError, OSError):
        return p.replace("\\", "/")


def parse_sources(answer: str) -> list[str]:
    for line in reversed(answer.splitlines()):
        s = line.strip().lstrip("*").strip()
        if s.upper().startswith("SOURCES:"):
            return [x.strip().strip("`") for x in s.split(":", 1)[1].split(",") if x.strip()]
    return []
