"""task：新しいセッションに対象のコピーの中でコードの課題を解かせ、ゲートの結果と差分を集める。

使い方:
  python task_run.py <対象リポジトリ> --tasks tasks.toml --out <作業フォルダ>/task [--n 3] [--ablate]
                     [--model sonnet] [--budget-usd 2] [--parallel 2] [--dry-run]

1 回ごとに対象を新しくコピーし（元は書き換えない）、git の基準のコミットを作ってから課題を実行する。
終わったら課題の verify を実行し、終了コード・出力・git diff --stat・expect_paths の下の変更の有無を記録する。
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib.claude_run import copy_repo, cost_stats, git_baseline, has_harness, preflight, run_claude  # noqa: E402


def _default_tools(t: dict) -> list[str]:
    """編集用のツールに加えて、課題の verify コマンドとファイルの削除を実行できるようにする。

    -p では Bash が既定で拒否される。Windows ではセッションが PowerShell ツールを使うので、両方を許可する。
    削除は git rm だけを許可する（リポジトリの外を消せないため）。消せないと、消した機能のテストが残る。
    """
    v = t["verify"]["cmd"] if isinstance(t["verify"], dict) else t["verify"]
    first = v.split("&&")[0].strip().split()[0] if v.strip() else ""
    tools = ["Read", "Grep", "Glob", "Edit", "Write", "Bash(git rm:*)", "PowerShell(git rm:*)"]
    if first:
        tools += [f"Bash({first}:*)", f"PowerShell({first}:*)"]
    return tools


def _verify_cmd(verify) -> list[str]:
    """verify は文字列か {cmd, shell}。shell は bash・sh・pwsh・cmd。既定は bash があれば bash。"""
    import shutil
    if isinstance(verify, dict):
        cmd, shell = verify["cmd"], verify.get("shell")
    else:
        cmd, shell = verify, None
    shell = shell or ("bash" if shutil.which("bash") else ("cmd" if sys.platform == "win32" else "sh"))
    if shell == "pwsh":
        return ["pwsh", "-NoProfile", "-Command", cmd]
    if shell == "cmd":
        return ["cmd", "/c", cmd]
    return [shutil.which(shell) or shell, "-c", cmd]


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("repo")
    ap.add_argument("--tasks", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--n", type=int, default=3)
    ap.add_argument("--ablate", action="store_true")
    ap.add_argument("--model")
    ap.add_argument("--budget-usd", type=float, default=2.0)
    ap.add_argument("--parallel", type=int, default=2)
    ap.add_argument("--timeout", type=int, default=1800)
    ap.add_argument("--verify-timeout", type=int, default=900)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    repo, out = Path(a.repo).resolve(), Path(a.out).resolve()
    if out == repo or repo in out.parents:
        print("--out は対象リポジトリの外にする。", file=sys.stderr)
        return 2
    tasks = tomllib.loads(Path(a.tasks).read_text(encoding="utf-8")).get("task", [])
    conds = ["harness"] + (["ablated"] if a.ablate else [])
    if a.ablate and not has_harness(repo):
        print("ハーネスのファイルが無いので、--ablate の条件は「あり」と同じになる。--ablate を外して実行する。", file=sys.stderr)
        conds = ["harness"]
    runs = len(tasks) * a.n * len(conds)
    print(f"課題 {len(tasks)} 件 × N={a.n} × 条件 {len(conds)} = {runs} 回。費用の上限 {runs * a.budget_usd:.2f} ドル")
    if a.dry_run or not tasks:
        return 0
    problem = preflight()
    if problem:
        print(problem, file=sys.stderr)
        return 3
    out.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="ha-task-"))

    def one(job):
        t, c, i = job
        try:
            return _one(t, c, i)
        except Exception as e:  # 1 件の失敗で、ほかの結果を失わないようにする
            r = {"is_error": True, "error": repr(e), "valid": False, "passed": False, "changed_files": [],
                 "cost_usd": None, "verify": {"exit_code": None, "tail": repr(e)}}
            return t["id"], c, r

    def _one(t, c, i):
        wd = work / f"{t['id']}-{c}-{i}"
        copy_repo(repo, wd, ablate=(c == "ablated"))
        git_baseline(wd)
        r = run_claude(t["prompt"], wd, model=a.model, budget_usd=a.budget_usd,
                       allowed_tools=t.get("allowed_tools") or _default_tools(t), permission_mode="acceptEdits",
                       timeout_s=a.timeout)
        try:
            v = subprocess.run(_verify_cmd(t["verify"]), cwd=wd, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=a.verify_timeout)
            r["verify"] = {"exit_code": v.returncode, "tail": (v.stdout + v.stderr)[-4000:]}
        except subprocess.TimeoutExpired:
            r["verify"] = {"exit_code": None, "tail": "timeout"}
        subprocess.run(["git", "add", "-A"], cwd=wd, capture_output=True)
        names = [n for n in subprocess.run(["git", "-c", "core.quotepath=off", "diff", "--cached", "--name-only", "-z"],
                                           cwd=wd, capture_output=True, text=True, encoding="utf-8").stdout.split("\0") if n]
        r["changed_files"] = names
        r["diff_stat"] = subprocess.run(["git", "diff", "--cached", "--stat"], cwd=wd, capture_output=True, text=True,
                                        encoding="utf-8").stdout[-4000:]
        r["expect_paths_hit"] = {p: any(n.startswith(p) for n in names) for p in t.get("expect_paths", [])}
        r["valid"] = r["verify"]["exit_code"] is not None
        r["passed"] = r["valid"] and r["verify"]["exit_code"] == 0 and all(r["expect_paths_hit"].values())
        d = out / t["id"]
        d.mkdir(exist_ok=True)
        (d / f"{c}-{i}.json").write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"{t['id']} {c}-{i}: verify={r['verify']['exit_code']} passed={r['passed']} cost={r['cost_usd']}")
        return t["id"], c, r

    jobs = [(t, c, i) for t in tasks for c in conds for i in range(1, a.n + 1)]
    with ThreadPoolExecutor(max_workers=max(1, a.parallel)) as ex:
        results = list(ex.map(one, jobs))
    if results and all(r.get("is_error") for *_, r in results):
        first = results[0][-1]
        print("すべての実行が失敗した。結果として集計しない。最初のエラー："
              + (first.get("error") or first.get("stderr_tail") or "")[:500], file=sys.stderr)
        return 4

    summary = {"repo": str(repo), "n": a.n, "conditions": conds, "tasks": []}
    for t in tasks:
        e = {"id": t["id"], "prompt": t["prompt"], "verify": str(t["verify"]), "runs": {}}
        for c in conds:
            rs = [r for tid, cc, r in results if tid == t["id"] and cc == c]
            valid = [r for r in rs if r["valid"]]
            e["runs"][c] = {
                "valid": len(valid), "passed": sum(r["passed"] for r in valid),
                "pass_rate": round(sum(r["passed"] for r in valid) / len(valid), 2) if valid else None,
                "changed_file_sets": [sorted(r["changed_files"]) for r in rs],
                **cost_stats(rs),
            }
        summary["tasks"].append(e)
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"書き出し：{out / 'summary.json'}（コピーは {work} に残してある。確認後に消してよい）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
