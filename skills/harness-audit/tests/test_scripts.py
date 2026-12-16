"""scripts/ の回帰テスト。標準ライブラリだけで動く。

  python -m unittest discover -s tests      # スキルのフォルダで実行する

claude を呼ぶ処理（probe・task の本番の実行）は費用がかかるので、ここでは試さない。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
SCRIPTS = SKILL / "scripts"
sys.path.insert(0, str(SCRIPTS))

from lib import claude_run, inventory, packs  # noqa: E402


def _write(root: Path, rel: str, text: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _audit(repo: Path, *args: str) -> subprocess.CompletedProcess:
    out = Path(tempfile.mkdtemp(prefix="ha-test-out-"))
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run([sys.executable, str(SCRIPTS / "audit.py"), "quick", str(repo), "--out", str(out), *args],
                          capture_output=True, text=True, encoding="utf-8", env=env)


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


class FrontmatterTest(unittest.TestCase):
    def test_brace_glob_in_flow_list_is_not_split(self):
        fm = inventory.parse_frontmatter('---\npaths: ["src/**/*.{ts,tsx}", "lib/*.js"]\n---\nbody\n')
        self.assertEqual(fm["paths"], ["src/**/*.{ts,tsx}", "lib/*.js"])

    def test_comma_separated_string(self):
        fm = inventory.parse_frontmatter("---\npaths: src/**/*.ts, docs/*.md\n---\n")
        self.assertEqual(fm["paths"], ["src/**/*.ts", "docs/*.md"])

    def test_block_list(self):
        fm = inventory.parse_frontmatter('---\npaths:\n  - "infra/**/*.tf"\n---\n')
        self.assertEqual(fm["paths"], ["infra/**/*.tf"])


class PurposeTest(unittest.TestCase):
    def test_known_ids(self):
        ids = packs.known_purposes()
        for k in ("web-service", "api", "iac", "iac-module", "library", "cli", "docs"):
            self.assertIn(k, ids)

    def test_unknown_purpose_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            _write(Path(d), "README.md", "# x\n")
            r = _audit(Path(d), "--purpose", "bogus-purpose")
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("bogus-purpose", r.stderr)


class AuditTest(unittest.TestCase):
    def test_print_missing_key_fails(self):
        with tempfile.TemporaryDirectory() as d:
            _write(Path(d), "README.md", "# x\n")
            r = _audit(Path(d), "--print", "no.such.key")
            self.assertEqual(r.returncode, 1)

    def test_repo_disable_all_hooks_is_detected(self):
        with tempfile.TemporaryDirectory() as d:
            _write(Path(d), ".claude/settings.json", json.dumps({"disableAllHooks": True}))
            r = _audit(Path(d), "--print", "enforcement.claude_settings.hooks_blocked")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(json.loads(r.stdout), True)

    def test_husky_v9_hooks_path_counts_as_installed(self):
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            _git(repo, "init", "-q")
            _write(repo, ".husky/pre-commit", "npm test\n")
            _git(repo, "config", "core.hooksPath", ".husky/_")
            r = _audit(repo, "--print", "enforcement.git_hooks.installed")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(json.loads(r.stdout).get("husky"), True)

    def test_backslash_and_too_deep_imports(self):
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            _write(repo, "docs/a.md", "x\n")
            _write(repo, "CLAUDE.md", "@docs\\a.md\n@d1.md\n")
            for i in range(1, 6):
                _write(repo, f"d{i}.md", f"@d{i + 1}.md\n" if i < 5 else "end\n")
            r = _audit(repo, "--print", "delivery.imports")
            self.assertEqual(r.returncode, 0, r.stderr)
            rows = json.loads(r.stdout)
            self.assertTrue(any(x.get("backslash") for x in rows), rows)
            deep = [x for x in rows if x.get("too_deep")]
            self.assertEqual([x["to"] for x in deep], ["d5.md"], rows)

    def test_branch_rules_are_detected(self):
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            _write(repo, "AGENTS.md", "# x\n\nBranch naming: `feature/<issue>-<desc>`. Squash merge only.\n"
                                      "Delete the branch after merge; run `git fetch --prune`.\n")
            _write(repo, ".github/settings.yml", "repository:\n  delete_branch_on_merge: true\nbranches:\n  - name: main\n")
            _write(repo, ".github/workflows/branch.yml",
                   "on: pull_request\njobs:\n  b:\n    runs-on: ubuntu-latest\n    steps:\n"
                   "      - run: echo \"${{ github.head_ref }}\" | grep -Eq '^(feature|fix)/'\n")
            r = _audit(repo, "--print", "stacks.common.expects")
            self.assertEqual(r.returncode, 0, r.stderr)
            st = {e["id"]: e["found"] for e in json.loads(r.stdout)}
            for k in ("branch-policy", "branch-cleanup", "branch-name-check", "branch-protection-code"):
                self.assertTrue(st.get(k), k)
            # 何も無いリポジトリでは見つからない（誤検出しない）
            with tempfile.TemporaryDirectory() as d2:
                _write(Path(d2), "README.md", "# x\n\nRun `make test`.\n")
                r2 = _audit(Path(d2), "--print", "stacks.common.expects")
                st2 = {e["id"]: e["found"] for e in json.loads(r2.stdout)}
                for k in ("branch-policy", "branch-cleanup", "branch-name-check", "branch-protection-code"):
                    self.assertFalse(st2.get(k), k)

    def test_single_root_manifest_is_normal_confidence(self):
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            _write(repo, "pyproject.toml", '[project]\nname = "x"\n')
            for i in range(4):
                _write(repo, f"src/x/m{i}.py", "x = 1\n")
            r = _audit(repo, "--print", "stacks")
            self.assertEqual(r.returncode, 0, r.stderr)
            stacks = json.loads(r.stdout)
            detected = {k: v for k, v in stacks.items() if isinstance(v, dict) and v.get("detected")}
            self.assertTrue(detected, "スタックが検出されていない")
            for v in detected.values():
                self.assertEqual(v["confidence"], "normal")


class ClaudeRunTest(unittest.TestCase):
    def test_cost_stats_uses_median(self):
        rs = [{"cost_usd": 0.1}, {"cost_usd": 0.2}, {"cost_usd": 3.0}, {"cost_usd": None}]
        s = claude_run.cost_stats(rs)
        self.assertEqual(s["median_cost_usd"], 0.2)
        self.assertEqual(s["runs_without_cost"], 1)

    @unittest.skipUnless(os.name == "nt", "claude.cmd（npm 版）は Windows だけ")
    def test_multiline_prompt_survives_cmd_shim(self):
        # 質問を引数で渡すと、cmd.exe が最初の改行より後を捨てる。標準入力で渡していれば全文が届く
        with tempfile.TemporaryDirectory() as d:
            fake = Path(d) / "claude.cmd"
            fake.write_text('@"%s" -c "import sys,json;d=sys.stdin.read();'
                            "print(json.dumps({'type':'result','result':d,'total_cost_usd':0.01}))\"\r\n"
                            % sys.executable, encoding="utf-8")
            orig = claude_run.claude_exe
            claude_run.claude_exe = lambda: str(fake)
            try:
                r = claude_run.run_claude("line one\n\n---\nSOURCES line", Path(d), model=None, budget_usd=0.1,
                                          allowed_tools=None, permission_mode=None, timeout_s=60)
            finally:
                claude_run.claude_exe = orig
            self.assertIn("SOURCES line", r["answer"])
            self.assertEqual(r["cost_usd"], 0.01)

    def test_has_harness(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertFalse(claude_run.has_harness(Path(d)))
            _write(Path(d), ".github/copilot-instructions.md", "x")
            self.assertTrue(claude_run.has_harness(Path(d)))


class UpdateCheckTest(unittest.TestCase):
    def test_lint_passes_on_this_skill(self):
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        r = subprocess.run([sys.executable, str(SCRIPTS / "update_check.py"), "--lint"],
                           capture_output=True, text=True, encoding="utf-8", env=env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_help_does_not_crash_without_utf8_env(self):
        env = {k: v for k, v in os.environ.items() if k != "PYTHONIOENCODING"}
        r = subprocess.run([sys.executable, str(SCRIPTS / "update_check.py"), "--help"],
                           capture_output=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr.decode("utf-8", "replace"))


if __name__ == "__main__":
    unittest.main()
