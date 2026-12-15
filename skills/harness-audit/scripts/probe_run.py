"""probe：まっさらなセッションに理解度の質問をし、答え・読んだファイル・費用を集める。

使い方:
  python probe_run.py <対象リポジトリ> --probes probes.toml --out <作業フォルダ>/probe [--n 3] [--ablate]
                      [--model sonnet] [--budget-usd 0.5] [--parallel 3] [--dry-run]

対象リポジトリはコピーしてから使い、元は書き換えない。判定（正答か・一致しているか）は人かモデルが
summary.json を読んで行う。このスクリプトは集めるだけ。
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib.claude_run import copy_repo, parse_sources, preflight, run_claude  # noqa: E402

INSTRUCTION = (
    "\n\n---\nこのリポジトリの中のファイルだけを根拠に答えてください。ファイルは編集しないでください。"
    "答えの最後の行に、根拠にしたファイルのパスをカンマ区切りで `SOURCES: path1, path2` の形で書いてください。"
)


def _has_harness(repo: Path) -> bool:
    return any((repo / n).exists() for n in ("AGENTS.md", "CLAUDE.md", ".claude", ".cursor", "GEMINI.md")) or \
        (repo / ".github" / "copilot-instructions.md").exists()


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("repo")
    ap.add_argument("--probes", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--n", type=int, default=3)
    ap.add_argument("--ablate", action="store_true", help="ハーネスを消したコピーでも同じ質問を実行する")
    ap.add_argument("--model")
    ap.add_argument("--budget-usd", type=float, default=0.5)
    ap.add_argument("--parallel", type=int, default=3)
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--dry-run", action="store_true", help="実行回数と費用の上限だけを表示する")
    a = ap.parse_args()

    repo, out = Path(a.repo).resolve(), Path(a.out).resolve()
    if out == repo or repo in out.parents:
        print("--out は対象リポジトリの外にする。", file=sys.stderr)
        return 2
    probes = tomllib.loads(Path(a.probes).read_text(encoding="utf-8")).get("probe", [])
    conds = ["harness"] + (["ablated"] if a.ablate else [])
    if a.ablate and not _has_harness(repo):
        print("ハーネスのファイルが無いので、--ablate の条件は「あり」と同じになる。--ablate を外して実行する。", file=sys.stderr)
        conds = ["harness"]
    runs = len(probes) * a.n * len(conds)
    print(f"質問 {len(probes)} 問 × N={a.n} × 条件 {len(conds)} = {runs} 回。費用の上限 {runs * a.budget_usd:.2f} ドル")
    if a.dry_run or not probes:
        return 0

    problem = preflight()
    if problem:
        print(problem, file=sys.stderr)
        return 3
    out.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="ha-probe-"))
    copies = {}
    for c in conds:
        removed = copy_repo(repo, work / c, ablate=(c == "ablated"))
        copies[c] = work / c
        if removed:
            (out / "ablated-removed.json").write_text(json.dumps(removed, ensure_ascii=False, indent=2), encoding="utf-8")

    jobs = [(p, c, i) for p in probes for c in conds for i in range(1, a.n + 1)]

    def one(job):
        p, c, i = job
        try:
            return _one(p, c, i)
        except Exception as e:  # 1 件の失敗で、ほかの結果（費用をかけたもの）を失わないようにする
            r = {"is_error": True, "error": repr(e), "answer": "", "sources": [], "canonical_in_sources": False,
                 "canonical_read": False, "cost_usd": None, "num_turns": None}
            return p["id"], c, i, r

    def _one(p, c, i):
        r = run_claude(p["question"] + INSTRUCTION, copies[c], model=a.model, budget_usd=a.budget_usd,
                       allowed_tools=["Read", "Grep", "Glob"], permission_mode=None, timeout_s=a.timeout)
        r["sources"] = parse_sources(r["answer"])
        canon = p.get("canonical_files", [])
        r["canonical_in_sources"] = any(any(s.endswith(cf) or cf in s for s in r["sources"]) for cf in canon)
        r["canonical_read"] = any(any(cf in f for f in r["files_read"]) for cf in canon)
        d = out / p["id"]
        d.mkdir(exist_ok=True)
        (d / f"{c}-{i}.json").write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"{p['id']} {c}-{i}: {r['seconds']}s cost={r['cost_usd']} error={r['is_error']}")
        return p["id"], c, i, r

    with ThreadPoolExecutor(max_workers=max(1, a.parallel)) as ex:
        results = list(ex.map(one, jobs))
    if all(r["is_error"] for *_, r in results):
        print("すべての実行が失敗した。答えとして集計しない。最初のエラー："
              + (results[0][3].get("error") or results[0][3].get("answer") or results[0][3].get("stderr_tail", ""))[:500],
              file=sys.stderr)
        return 4

    summary = {"repo": str(repo), "n": a.n, "conditions": conds, "probes": []}
    for p in probes:
        entry = {"id": p["id"], "question": p["question"], "answer_key": p.get("answer_key", ""),
                 "canonical_files": p.get("canonical_files", []), "runs": {}}
        for c in conds:
            rs = [r for pid, cc, _, r in results if pid == p["id"] and cc == c]
            costs = [r["cost_usd"] for r in rs if r["cost_usd"] is not None]
            ok = [r for r in rs if not r["is_error"]]
            entry["runs"][c] = {
                "answers": [r["answer"] for r in ok],
                "sources": [r["sources"] for r in rs],
                "canonical_in_sources": sum(r["canonical_in_sources"] for r in rs),
                "canonical_read": sum(r["canonical_read"] for r in rs),
                "errors": sum(r["is_error"] for r in rs),
                "mean_cost_usd": round(sum(costs) / len(costs), 4) if costs else None,
                "mean_turns": round(sum(r["num_turns"] or 0 for r in rs) / len(rs), 1) if rs else None,
            }
        summary["probes"].append(entry)
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"書き出し：{out / 'summary.json'}（コピーは {work} に残してある。確認後に消してよい）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
