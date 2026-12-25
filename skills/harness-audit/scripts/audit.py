#!/usr/bin/env python3
"""harness-audit の静的監査。対象リポジトリは読むだけで、書き換えない。

使い方:
    python audit.py quick <対象リポジトリ> --out <作業フォルダ> [--config <toml>] [--max-list 30]

出力:
    <作業フォルダ>/result.json      機械判定の全結果
    <作業フォルダ>/report-draft.md  採点表の骨組み（点は空欄。根拠を確かめてから埋める）
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import clarity, complexity, config, delivery, enforcement, inventory, measure, packs, pitfalls, report  # noqa: E402
from lib.fsutil import scan  # noqa: E402


def _commit(root: Path) -> str:
    try:
        r = subprocess.run(["git", "-C", str(root), "rev-parse", "--short", "HEAD"], capture_output=True,
                           text=True, timeout=10)
        return r.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


PURPOSE_ALIASES = {
    "infrastructure": "iac", "infra": "iac", "terraform": "iac", "iac-repo": "iac",
    "web": "web-service", "webapp": "web-service", "web-app": "web-service", "service": "web-service",
    "backend": "api", "rest-api": "api", "ui": "frontend", "spa": "frontend",
    "data": "data-pipeline", "pipeline": "data-pipeline", "etl": "data-pipeline", "dbt": "data-pipeline",
    "lib": "library", "package": "library", "documentation": "docs", "doc": "docs",
    "kubernetes": "k8s-config", "k8s": "k8s-config", "helm": "k8s-config",
    "terraform-module": "iac-module", "machine-learning": "ml",
}


def run_quick(root: Path, out: Path, cfg_path: Path | None, max_list: int,
              purpose: list[str] | None = None) -> dict:
    t0 = time.time()
    cfg, cfg_src = config.load(root, cfg_path)
    repo = scan(root, cfg["exclude"])
    inv = inventory.collect(repo, cfg)
    deliv = delivery.analyze(repo, inv, cfg)
    clar = clarity.analyze(repo, inv, cfg)
    inv["_must_ids"] = clar["rule_ids"]["must"]
    enf = enforcement.analyze(repo, inv, cfg, clar.pop("_occurrences"))
    inv.pop("_must_ids", None)
    gate_files = list(enf["gates"]["referenced"].keys()) + enf["gates"]["unreferenced"]
    spec_files = inv["specs"] or [f for f in repo.files if f.endswith(".md") and f.startswith("docs/")][:2000]
    meas = measure.analyze(repo, spec_files)
    pits = pitfalls.analyze(repo, inv)
    cplx = complexity.analyze(repo, inv, deliv, cfg)
    purposes = purpose or list((cfg.get("purpose") or {}).get("kind") or [])
    if isinstance(purposes, str):
        purposes = [purposes]
    # よく使われる別名は正式な ID に直す（eval で `--purpose infrastructure` が 3 回続けて渡された）
    purposes = [PURPOSE_ALIASES.get(p.lower(), p) for p in purposes]
    # 打ち間違えた目的を黙って受け取ると、その目的に当てはまらない期待がすべて N/A になる
    unknown = sorted(set(purposes) - packs.known_purposes())
    if unknown:
        raise SystemExit(f"目的の ID が分からない：{', '.join(unknown)}。使える ID：{', '.join(sorted(packs.known_purposes()))}")
    declared = list((cfg.get("stacks") or {}).get("declared") or [])
    stacks = packs.analyze(repo, gate_files, spec_files, purposes, declared)
    langs = packs.languages(repo)
    # パックの非機能要件（データの鮮度など）のコード上の形跡も、要約の「コード上の形跡」に入れる。
    # measure の固定のパターンは API と基盤のものだけで、dbt の loaded_at_field などが 0 件と出ていた
    ce = meas["nfr"]["code_evidence"]
    for pid, st in stacks.items():
        for n in st.get("nfr", []) if st.get("detected") else []:
            ce[f"{pid}:{n['id']}"] = n.get("code_hits", [])
    result = {
        "meta": {"repo": str(root), "commit": _commit(root), "config": cfg_src,
                 "files_scanned": len(repo.files), "seconds": round(time.time() - t0, 1),
                 "note": "機械判定は推定を含む。採点に使う前に根拠のファイルを開いて確かめる"},
        "inventory": inv, "delivery": deliv, "clarity": clar, "enforcement": enf,
        "measure": meas, "pitfalls": pits, "complexity": cplx, "stacks": stacks,
        "languages": langs, "unpacked_languages": packs.unpacked_languages(stacks, langs),
        "purposes": purposes,
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "report-draft.md").write_text(report.render(result, max_list), encoding="utf-8")
    return result


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except AttributeError:
            pass
    ap = argparse.ArgumentParser(description="ハーネスの静的監査")
    sub = ap.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("quick", help="棚卸しと静的指標を集める")
    q.add_argument("repo", type=Path)
    q.add_argument("--out", type=Path, required=True)
    q.add_argument("--config", type=Path)
    q.add_argument("--max-list", type=int, default=30)
    q.add_argument("--print", dest="print_key", help="result.json の一部だけを表示する（例：enforcement.done_command）。"
                   "監査は毎回やり直し、--out のファイルも書き直す")
    q.add_argument("--purpose", action="append", help="リポジトリの目的（web-service・iac-module など。複数可）。"
                   "指定すると、目的に当てはまらない期待を N/A にする")
    args = ap.parse_args()

    root = args.repo.resolve()
    if not root.is_dir():
        print(f"対象のフォルダが見つからない：{root}", file=sys.stderr)
        return 2
    out = args.out.resolve()
    if out == root or root in out.parents:
        print("--out は対象リポジトリの外にする（監査の作業ファイルを対象に混ぜないため）", file=sys.stderr)
        return 2
    result = run_quick(root, out, args.config, args.max_list, args.purpose)
    if args.print_key:
        node = result
        for k in args.print_key.split("."):
            if not isinstance(node, dict) or k not in node:
                print(f"result.json に {args.print_key} が無い（{k} で止まった）", file=sys.stderr)
                return 1
            node = node[k]
        print(json.dumps(node, ensure_ascii=False, indent=2))
        return 0
    print(report._summary(result, args.max_list))
    print(f"\n書き出し：{out / 'result.json'}\n書き出し：{out / 'report-draft.md'}"
          f"\n（{result['meta']['files_scanned']} ファイル・{result['meta']['seconds']} 秒）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
