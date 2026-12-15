#!/usr/bin/env python3
"""公開リポジトリに新しい版があるかを確かめ、利用者が同意したときだけ更新する。

使い方:
  python update_check.py            # 確かめるだけ（JSON を出す。何も書き換えない）
  python update_check.py --apply    # 最新の版で置き換える（前の版はバックアップに残す）

確かめられないとき（ネットワークが無いなど）は status = "unknown" を出して終わる。
監査そのものは止めない。
"""
from __future__ import annotations

import argparse
import io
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


def parse_version(s: str) -> tuple[int, ...]:
    return tuple(int(p) for p in s.strip().split(".") if p.isdigit())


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
    if rv > lv:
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
            info["reason"] = "取得した版に SKILL.md が無い"
            return info
        backup = SKILL_DIR.with_name(f"{SKILL_DIR.name}.bak-{time.strftime('%Y%m%d-%H%M%S')}")
        shutil.copytree(SKILL_DIR, backup)
        for p in SKILL_DIR.iterdir():
            shutil.rmtree(p) if p.is_dir() else p.unlink()
        for p in new_dir.iterdir():
            (shutil.copytree if p.is_dir() else shutil.copy2)(p, SKILL_DIR / p.name)
    info["applied"] = True
    info["backup"] = str(backup)
    return info


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="新しい版があれば置き換える")
    a = ap.parse_args()
    res = apply() if a.apply else check()
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
