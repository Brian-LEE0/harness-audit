#!/usr/bin/env python3
"""公開リポジトリに新しいバージョンがあるかを確かめ、利用者が同意したときだけ更新する。

使い方:
  python update_check.py            # 確かめるだけ（JSON を出す。何も書き換えない）
  python update_check.py --apply    # 最新のバージョンで置き換える（前のバージョンはバックアップに残す）
  python update_check.py --lint     # 公開する前に VERSION を検査する（書式・未来の日付・CHANGELOG の先頭）

バージョンの付け方：公開した日の YYYY.MM.DD。同じ日の 2 回目以降は YYYY.MM.DD.N（N = 1, 2, ...）。

確かめられないとき（ネットワークが無いなど）は status = "unknown" を出して終わる。
監査そのものは止めない。
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import re
import json
import os
import shutil
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

REPO = "Brian-LEE0/harness-audit"
BRANCH = "main"
REMOTE_VERSION_URL = f"https://raw.githubusercontent.com/{REPO}/{BRANCH}/skills/harness-audit/VERSION"
REMOTE_CHANGELOG_URL = f"https://raw.githubusercontent.com/{REPO}/{BRANCH}/skills/harness-audit/CHANGELOG.md"
ARCHIVE_URL = f"https://github.com/{REPO}/archive/refs/heads/{BRANCH}.zip"
SKILL_DIR = Path(__file__).resolve().parent.parent
DEV_MARKER = ".harness-audit-dev"
OPT_OUT_ENV = "HARNESS_AUDIT_NO_UPDATE_CHECK"
TIMEOUT = 5


# 誤って未来の日付で公開したバージョン。2026.12.15.1・2026.12.15.2 に読み替えた
WITHDRAWN = {"2026.12.16", "2026.12.17"}
VERSION_RE = re.compile(r"^(\d{4})\.(\d{2})\.(\d{2})(?:\.([1-9]\d*))?$")


def parse_version(s: str) -> tuple[int, ...]:
    return tuple(int(p) for p in s.strip().split(".") if p.isdigit())


def is_future(v: tuple[int, ...]) -> bool:
    """バージョンの日付が明日より後なら True（時差の分は 1 日の余裕を見る）。"""
    if len(v) < 3:
        return False
    try:
        d = dt.date(v[0], v[1], v[2])
    except ValueError:
        return False
    return d > dt.date.today() + dt.timedelta(days=1)


def lint() -> dict:
    v = (SKILL_DIR / "VERSION").read_text(encoding="utf-8").strip()
    errors = []
    m = VERSION_RE.match(v)
    if not m:
        errors.append(f"VERSION の書式が違う：{v!r}（YYYY.MM.DD か YYYY.MM.DD.N）")
    else:
        try:
            dt.date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            errors.append(f"VERSION の日付が無い日付：{v}")
        if is_future(parse_version(v)):
            errors.append(f"VERSION が未来の日付：{v}（今日は {dt.date.today():%Y.%m.%d}。同じ日なら .N を増やす）")
    log = (SKILL_DIR / "CHANGELOG.md").read_text(encoding="utf-8") if (SKILL_DIR / "CHANGELOG.md").exists() else ""
    head = re.search(r"^## (\S+)", log, re.M)
    if not head or head[1] != v:
        errors.append(f"CHANGELOG.md の先頭の見出し（{head[1] if head else 'なし'}）が VERSION（{v}）と違う")
    return {"version": v, "ok": not errors, "errors": errors}


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "harness-audit-update-check"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.read()


def install_kind() -> str:
    parts = {p.lower() for p in SKILL_DIR.parts}
    if "plugins" in parts or "marketplaces" in parts:
        return "plugin"
    return "folder"


def check() -> dict:
    local = (SKILL_DIR / "VERSION").read_text(encoding="utf-8").strip() if (SKILL_DIR / "VERSION").exists() else ""
    out = {"local": local, "remote": None, "status": "unknown", "install": install_kind(), "skill_dir": str(SKILL_DIR)}
    if os.environ.get(OPT_OUT_ENV) or (SKILL_DIR / DEV_MARKER).exists():
        out["status"] = "skipped"
        out["reason"] = f"{OPT_OUT_ENV} が設定されているか、開発用の印（{DEV_MARKER}）がある"
        return out
    try:
        remote = fetch(REMOTE_VERSION_URL).decode("utf-8").strip()
    except Exception as e:  # ネットワークが無くても監査は続ける
        out["reason"] = f"取得できない：{type(e).__name__}"
        return out
    out["remote"] = remote
    lv, rv = parse_version(local or "0"), parse_version(remote)
    local_future = is_future(lv) or local in WITHDRAWN
    if local_future:
        out["note"] = "手元のバージョンの日付が未来になっている（以前の誤ったバージョン）。公開リポジトリのバージョンと違えば更新を案内する"
    if rv > lv or (local_future and rv != lv):
        out["status"] = "update-available"
        try:
            log = fetch(REMOTE_CHANGELOG_URL).decode("utf-8")
            out["changes"] = log.split("\n## ", 2)[1].strip()[:1500] if "\n## " in log else ""
        except Exception:
            out["changes"] = ""
        if out["install"] == "plugin":
            out["how"] = "/plugin marketplace update harness-audit を実行する（プラグインはこのスクリプトで書き換えない）"
        else:
            out["how"] = f"python {Path(__file__).resolve()} --apply"
    elif rv < lv:
        out["status"] = "local-newer"
    else:
        out["status"] = "up-to-date"
    return out


def apply() -> dict:
    info = check()
    if info["status"] != "update-available":
        return info
    if info["install"] == "plugin":
        info["applied"] = False
        return info
    data = fetch(ARCHIVE_URL)
    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            z.extractall(tmp)
        roots = [p for p in Path(tmp).iterdir() if p.is_dir()]
        new_dir = roots[0] / "skills" / "harness-audit" if roots else None
        if not new_dir or not (new_dir / "SKILL.md").exists():
            info["applied"] = False
            info["reason"] = "取得したバージョンに SKILL.md が無い"
            return info
        # バックアップは skills/ の外に置く。skills/ の中に置くと、同じ名前の skill が 2 つ読み込まれる
        backup = SKILL_DIR.parent.parent / "skill-backups" / f"{SKILL_DIR.name}-{time.strftime('%Y%m%d-%H%M%S')}"
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(SKILL_DIR, backup, ignore=shutil.ignore_patterns("__pycache__"))
        try:
            _replace_contents(SKILL_DIR, new_dir)
        except OSError as e:
            # 途中で失敗したら、バックアップから元に戻す
            _replace_contents(SKILL_DIR, backup)
            info["applied"] = False
            info["reason"] = f"置き換えの途中で失敗したので元のバージョンに戻した：{e}"
            info["backup"] = str(backup)
            return info
    info["applied"] = True
    info["backup"] = str(backup)
    return info


def _replace_contents(dst: Path, src: Path) -> None:
    for p in dst.iterdir():
        shutil.rmtree(p) if p.is_dir() else p.unlink()
    for p in src.iterdir():
        (shutil.copytree if p.is_dir() else shutil.copy2)(p, dst / p.name)


def main() -> int:
    # --help の日本語を cp1252 のコンソールに出して落ちないよう、引数を読む前に切り替える
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="新しいバージョンがあれば置き換える")
    ap.add_argument("--lint", action="store_true", help="公開する前に VERSION を検査する")
    a = ap.parse_args()
    if a.lint:
        res = lint()
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    res = apply() if a.apply else check()
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
