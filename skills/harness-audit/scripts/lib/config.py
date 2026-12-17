"""設定の読み込み。対象リポジトリの harness-audit.toml を既定値に重ねる。"""
from __future__ import annotations

import copy
import tomllib
from pathlib import Path

DEFAULTS: dict = {
    "exclude": [
        ".git", "node_modules", ".venv", "venv", "env", "dist", "build", "out", "target",
        "__pycache__", ".terraform", ".next", ".nuxt", "coverage", ".ruff_cache",
        ".pytest_cache", ".mypy_cache", ".tox", ".idea", ".vscode-test",
        ".claude/worktrees", ".git-worktrees",
        "vendor", "third_party", "third-party", "bin", "obj", ".gradle", "Pods", ".dart_tool",
        ".turbo", ".nx", ".cache", "bazel-bin", "bazel-out", "bazel-testlogs",
    ],
    "budgets": {
        "agents_md_lines": 100,
        "claude_md_lines": 200,
        "rule_file_lines": 80,
        "skill_md_lines": 500,
        "always_loaded_lines": 600,
        "always_loaded_rules": 150,
        "max_hops": 1,
    },
    "rules": {
        # 規則の本文がある場所（.claude/rules は常に含める）
        "dirs": [],
        # 規則 ID の形。例：RULE-DM-031・GEN-001・PY-ERR-001
        "id_pattern": r"\b[A-Z][A-Z0-9]{1,7}(?:-[A-Z][A-Z0-9]{0,7}){0,2}-\d{3,4}\b",
        "id_exclude_prefixes": ["SHA", "ISO", "RFC", "CVE", "CWE", "UTF", "ADR", "PR", "MR",
                                "ISSUE", "JIS", "IEC", "PEP", "GHSA", "TLS", "ES"],
        # 必須の規則を示す印（同じ行にあれば必須とみなす）
        "must_markers": ["MUST", "MUST NOT", "SHALL", "NEVER", "ALWAYS", "REQUIRED", "Do not", "Don't",
                         "🔴", "必須", "禁止", "Lv1", "BLOCKER"],
    },
    "gates": {
        # 検査スクリプトを置くフォルダ
        "dirs": ["scripts/checks", "scripts/check", "scripts/verify", "scripts/lint",
                 "tools/scripts", "tools/checks", "tools/lint-rules", "ci/checks", "checks"],
    },
    "hooks_blocked": None,  # true / false / None（不明）
    "lexicons": ["ja", "en", "ko"],
}


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load(repo_root: Path, explicit: Path | None) -> tuple[dict, str]:
    path = explicit or (repo_root / "harness-audit.toml")
    if path.is_file():
        with path.open("rb") as f:
            data = tomllib.load(f)
        cfg = _merge(DEFAULTS, data)
        if "exclude_extra" in data:
            cfg["exclude"] = cfg["exclude"] + list(data["exclude_extra"])
        return cfg, str(path)
    return copy.deepcopy(DEFAULTS), "（設定ファイルなし。既定値を使用）"
