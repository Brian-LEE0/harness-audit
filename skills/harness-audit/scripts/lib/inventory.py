"""棚卸し：ハーネスを構成するファイルを集める。"""
from __future__ import annotations

import json
import re

from .fsutil import Repo, glob_match, line_count, match_any, text_of

ENTRY_ALT = [
    ".github/copilot-instructions.md", "GEMINI.md", ".windsurfrules", ".cursorrules",
    ".cursor/rules/*", ".github/instructions/*.md", "CLAUDE.local.md",
    ".github/instructions/**/*.instructions.md", ".junie/guidelines.md", ".clinerules", ".clinerules/*",
    ".roo/rules/**", "CONVENTIONS.md", ".kiro/steering/**",
]
RULE_DIR_RE = re.compile(r"(^|/)([\w.-]*(rules|conventions|guidelines|standards|policies)[\w.-]*)/", re.I)


def _split_commas(s: str) -> list[str]:
    """`{}` と `[]` の外のカンマだけで分ける。`src/**/*.{ts,tsx}` を 2 つに割らない。"""
    parts, depth, cur = [], 0, ""
    for ch in s:
        if ch in "{[":
            depth += 1
        elif ch in "}]":
            depth = max(0, depth - 1)
        if ch == "," and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    parts.append(cur)
    return parts


def parse_frontmatter(text: str) -> dict:
    """先頭の YAML フロントマターから、単純なキーと `paths`/`globs` のリストだけを取り出す。"""
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end < 0:
        return {}
    body = text[3:end]
    out: dict = {}
    key = None
    for raw in body.splitlines():
        line = raw.rstrip()
        m = re.match(r"^([A-Za-z_][\w-]*)\s*:\s*(.*)$", line)
        if m:
            key, val = m.group(1), m.group(2).strip()
            if val.startswith("[") and val.endswith("]"):
                out[key] = [v.strip().strip("'\"") for v in _split_commas(val[1:-1]) if v.strip()]
            elif val:
                v = val.strip("'\"")
                out[key] = [s.strip() for s in _split_commas(v)] if key in ("paths", "globs") else v
            else:
                out[key] = []
            continue
        m = re.match(r"^\s*-\s*(.+)$", line)
        if m and key and isinstance(out.get(key), list):
            out[key].append(m.group(1).strip().strip("'\""))
    return out


def collect(repo: Repo, cfg: dict) -> dict:
    files = repo.files
    inv: dict = {}

    root_entries = [f for f in ("CLAUDE.md", ".claude/CLAUDE.md", "AGENTS.md") if f in files]
    nested_claude = [f for f in files if f.endswith("/CLAUDE.md") and f != ".claude/CLAUDE.md"]
    nested_agents = [f for f in files if f.endswith("/AGENTS.md")]
    inv["entry"] = {
        "root": [{"path": f, "lines": line_count(repo, f)} for f in root_entries],
        "nested_claude_md": [{"path": f, "lines": line_count(repo, f)} for f in nested_claude],
        "nested_agents_md": [{"path": f, "lines": line_count(repo, f)} for f in nested_agents],
        "other_tools": match_any(repo, ENTRY_ALT),
    }

    rules = []
    for f in match_any(repo, [".claude/rules/**/*.md"]):
        fm = parse_frontmatter(text_of(repo, f))
        paths = fm.get("paths") or fm.get("globs") or []
        if isinstance(paths, str):
            paths = [paths]
        rules.append({"path": f, "lines": line_count(repo, f), "paths": paths,
                      "frontmatter_keys": sorted(fm.keys())})
    inv["claude_rules"] = rules

    # 規則の本文を置いたフォルダ（設定 + 自動推定）
    rule_docs = set()
    for d in cfg["rules"]["dirs"]:
        rule_docs.update(f for f in files if f.startswith(d.rstrip("/") + "/") and f.endswith(".md"))
    auto_dirs = set()
    for f in files:
        if not f.endswith(".md") or f.startswith(".claude/") or "/skills/" in f or \
                re.search(r"(^|/)(examples?|samples?|tests?|fixtures|vendor|third_party|node_modules)/", f):
            continue
        m = RULE_DIR_RE.search(f)
        if m:
            auto_dirs.add(f[: m.end(2)])
    for d in auto_dirs:
        rule_docs.update(f for f in files if f.startswith(d + "/") and f.endswith(".md"))
    inv["rule_docs"] = {
        "dirs": sorted({f.rsplit("/", 1)[0] for f in rule_docs}),
        "files": [{"path": f, "lines": line_count(repo, f)} for f in sorted(rule_docs)],
    }

    skills = []
    for f in match_any(repo, [".claude/skills/*/SKILL.md", "**/.claude/skills/*/SKILL.md"]):
        fm = parse_frontmatter(text_of(repo, f))
        desc = fm.get("description", "")
        skills.append({"path": f, "lines": line_count(repo, f), "name": fm.get("name", ""),
                       "description_chars": len(desc) if isinstance(desc, str) else 0})
    inv["skills"] = skills
    inv["agents"] = [{"path": f, "lines": line_count(repo, f)}
                     for f in match_any(repo, [".claude/agents/*.md", ".github/agents/*.md"])]
    inv["commands"] = [{"path": f, "lines": line_count(repo, f)}
                       for f in match_any(repo, [".claude/commands/**/*.md", "**/.claude/commands/**/*.md"])]

    settings = {}
    for f in (".claude/settings.json", ".claude/settings.local.json"):
        if f in files:
            raw = text_of(repo, f)
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                data = {"_parse_error": True}
            perms = data.get("permissions", {}) if isinstance(data, dict) else {}
            hooks = data.get("hooks", {}) if isinstance(data, dict) else {}
            hook_cmds = []
            for event, entries in (hooks or {}).items():
                for e in entries or []:
                    for h in e.get("hooks", []) if isinstance(e, dict) else []:
                        hook_cmds.append({"event": event, "matcher": e.get("matcher", ""),
                                          "command": h.get("command", "")})
            settings[f] = {
                "allow": perms.get("allow", []), "ask": perms.get("ask", []),
                "deny": perms.get("deny", []), "hooks": hook_cmds,
                "parse_error": bool(isinstance(data, dict) and data.get("_parse_error")),
            }
    inv["claude_settings"] = settings
    inv["mcp"] = [f for f in files if f == ".mcp.json"]

    inv["specs"] = match_any(repo, ["specs/**/*.md", "docs/specs/**/*.md", "spec/**/*.md",
                                    "**/SPEC.md", "**/requirements.md", "**/design.md"])[:500]
    inv["adr"] = match_any(repo, ["**/adr/*.md", "**/adrs/*.md", "**/decisions/*.md",
                                  "**/ADR-*.md", "**/adr-*.md"])
    inv["templates"] = match_any(repo, ["**/templates/**/*", "**/*template*.md",
                                        "docs/examples/**/*"])[:200]
    return inv


def all_harness_docs(inv: dict) -> list[str]:
    out = [e["path"] for e in inv["entry"]["root"]]
    out += [e["path"] for e in inv["entry"]["nested_claude_md"]]
    out += [e["path"] for e in inv["entry"]["nested_agents_md"]]
    out += [r["path"] for r in inv["claude_rules"]]
    out += [r["path"] for r in inv["rule_docs"]["files"]]
    out += [s["path"] for s in inv["skills"]]
    out += [a["path"] for a in inv["agents"]]
    out += [f for f in inv["entry"]["other_tools"] if f.endswith(".md")]
    seen, uniq = set(), []
    for f in out:
        if f not in seen:
            seen.add(f)
            uniq.append(f)
    return uniq


__all__ = ["collect", "all_harness_docs", "parse_frontmatter", "glob_match"]
