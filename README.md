# harness-audit

A Claude Code skill that answers one question about a repository:

> **Will a fresh Claude Code session, starting with no prior context, find the same rules, interpret them the same way, and produce the same quality of work every time?**

The "harness" is everything a repository gives an AI agent to read, follow, and be stopped by: `CLAUDE.md`, `AGENTS.md`, `.claude/rules`, skills, agents, permission settings, git hooks, CI gates, specs, and templates. Having these files is only the starting point. If a rule is hard to find, open to interpretation, or written in two places with different values, results drift from session to session. This skill scores that drift.

It does two things:

1. **Audit** an existing harness: first hunt for verified defects (instruction files checked against code, gates tested by injecting violations into a copy, rules checked against linter configs, the done command compared with pre-commit and CI). The quick script also lists config-gap candidates to check: files no path-scoped rule covers, one-sided `permissions.deny` pairs (`terraform apply` denied but not `destroy`), installs that do not enforce the lockfile, GitHub Actions not pinned to a SHA or missing `permissions`/`timeout-minutes`, unpinned MCP servers, secret-scanner allowlists, runtime versions that differ across files (`.python-version`, `requires-python`, `engines.node`), hygiene hooks that will fail on the repository's own files (`check-json` on JSONC, `check-yaml` on custom tags), and linter rules that the rule docs cite but the linter config does not enable. It also flags complexity: too many always-loaded rules, exception-heavy or deeply nested rule files, the same rule copied across files or reworded with a different value, and rules that point to files or `paths` globs that no longer exist. These candidates appear as a checklist at the top of the report draft's defect section, to be verified one by one. Counts cited as evidence come with the command that reproduces them, and recommendations are checked against the defects found so they do not reintroduce one. It then produces an evidence-backed scorecard (`file:line`) with 3–5 prioritized recommendations.
2. **Build** a harness where none exists. It first decides what the repository is for (web service, API, library, data pipeline, IaC, and 9 more types), then creates a harness and system specs that fit that purpose. It leaves plans awaiting approval (`Draft` and similar) untouched and points to them from its own report instead.

> The skill's instructions and reference files are written in **Japanese**. Claude reads them in any language, and you can talk to it in English, Japanese, or Korean.

## How it scores

Each relevant area is scored 0–5 across **5 stages**:

| Stage | Question |
|---|---|
| ① Written down | Are the rules and specs documented in statements you can check yes/no? |
| ② Paved path | For things you create again and again (endpoints, tables, modules), is there one template, generator or exemplar to copy, and does it pass the gates? |
| ③ Loaded | Is there one entry document that links to every rule, and are the rules that matter loaded into context within a line budget? |
| ④ Enforced | Does a gate actually stop violations, and has anyone tried to break it? |
| ⑤ Measured | Are exceptions counted with a ceiling, and is agreement across fresh sessions re-measured after harness changes and on a schedule? |

…and **6 clarity attributes**: easy to find, checkable, one source of truth, no contradictions, predictable structure, has examples.

Every judgment criterion comes with pass / fail / borderline examples, so scores stay consistent without rigid rules. Cells that don't apply to the repository's purpose are marked "–" with a reason instead of being forced into a score.

The areas are 13 concerns in 4 groups, and each concern belongs to exactly one group. A boundary table decides which concern scores a given rule, so the same defect is never penalized twice:

| Group | Concerns |
|---|---|
| Foundation | rule ledger and definition of done; Claude Code settings (which instruction files load, settings layers, skill and subagent tool scope, MCP servers and plugins, sandbox) |
| Design | technology choices and versions; folder layout and file naming; layer dependencies and module boundaries; system specs |
| Quality | coding conventions and static analysis, per language, library and design pattern (complexity, duplication, dead code, baselines for existing violations, comment rules); test policy; keeping specs and docs in sync with code; the change workflow (where and in what form each change's spec is written before coding, and how it is merged back into the living spec, following the common shape of OpenSpec, Spec Kit and Kiro; branch strategy, branch naming, protected branches, merge method and post-merge branch cleanup; commit message and PR description conventions and their CI checks) |
| Operations | secrets, permissions and production rollout; API limits and SLOs; availability and recovery (RTO / RPO, backups) |

It scores the harness, not the code: one complex function costs no points, but having no complexity limit, or not checking it, does. Polyglot repositories get one code-quality row per language.

Comment rules follow published style guides (Google, PEP 8, the Linux kernel): comments explain why, not what; change history, dates and commented-out code belong in git, the changelog or ADRs, not in the source; every TODO links to an issue. The skill checks that these rules are written down and enforced by a linter (for example ruff `ERA001` / `TD003`).

`AGENTS.md` is checked against how Claude Code actually loads it: it is read directly only when no `CLAUDE.md` exists in that directory or above (Claude Code v2.1.277+, default setting). If both exist, `CLAUDE.md` must import it with `@AGENTS.md`, or the rules in `AGENTS.md` are silently skipped.

On larger repositories the skill splits independent work across subagents: rows by group or stack, code quality by language, one gate check per subagent. The main session then merges the results and checks them for double counting.

It also checks non-functional requirements (SLA / SLO / SLI, availability, data freshness): are they written as numbers with units, and can they be traced into code (timeouts, alerts, SLO definitions)?

If your organization blocks repository hooks (`allowManagedHooksOnly`), the skill looks for enforcement elsewhere: a verify command, `permissions.deny`, git hooks, and CI.

## Modes

| Mode | What it does | Cost |
|---|---|---|
| `quick` (default) | Static inventory, gates, metrics, and a draft scorecard. Never modifies the target | Low |
| `spec` | Checks that non-functional requirements are measurable and traceable to code | Medium |
| `probe` | Asks N fresh `claude -p` sessions the same questions; measures accuracy and agreement, with and without the harness | Medium (shows the cost cap and asks first) |
| `task` | Has N fresh sessions solve a task in a copy of the repo; measures gate pass rate | High (shows the cost cap and asks first) |
| `build` | Golden path: measure → decide purpose → settle specs → entry doc and gates → re-measure | Medium |

## Install

### Option 1: plugin marketplace (recommended)

In Claude Code:

```
/plugin marketplace add Brian-LEE0/harness-audit
/plugin install harness-audit@harness-audit
```

### Option 2: copy the skill folder

macOS / Linux:

```bash
git clone https://github.com/Brian-LEE0/harness-audit.git
mkdir -p ~/.claude/skills
cp -r harness-audit/skills/harness-audit ~/.claude/skills/
```

Windows (PowerShell):

```powershell
git clone https://github.com/Brian-LEE0/harness-audit.git; New-Item -ItemType Directory -Force "$HOME\.claude\skills" | Out-Null; Copy-Item -Recurse harness-audit\skills\harness-audit "$HOME\.claude\skills\"
```

To install for one project only, copy it into `<project>/.claude/skills/` instead.

### Updates

The first time the skill runs in a session, it compares its `VERSION` with this repository's and, if a newer version exists, shows the changes and asks before updating. Folder installs are updated by `scripts/update_check.py --apply` (the previous version is kept in `skill-backups/` next to your `skills/` folder, so it is not loaded as a second skill). Plugin installs are told to run `/plugin marketplace update harness-audit`. Set `HARNESS_AUDIT_NO_UPDATE_CHECK=1` to turn the check off.

### Requirements

- Python 3.11 or later (the scripts use only the standard library)
- git
- For `probe` / `task`: the `claude` CLI, logged in (`claude auth status` should show `"loggedIn": true`). If your organization sets a minimum CLI version, update first (`claude update`).

## Usage

Just ask Claude Code. For example:

- "Audit the harness in this repo. Will new sessions produce the same quality?"
- "Check whether our CLAUDE.md and rules actually work. Hooks are disabled by org policy."
- "I want to set up a harness from scratch for a dbt pipeline that runs every morning."
- 「このリポジトリのハーネスを評価して」
- 「하네스 품질 검사해줘」

You can also run the static check directly:

```bash
python ~/.claude/skills/harness-audit/scripts/audit.py quick <path-to-repo>
```

## Repository layout

```
.claude-plugin/marketplace.json   Plugin catalog for /plugin marketplace add
skills/harness-audit/
├── SKILL.md                      What Claude reads first
├── README.md                     Folder guide for humans (Japanese)
├── references/                   Scoring model, modes, per-concern criteria, per-stack notes, build guides
├── packs/*.toml                  What each stack is expected to have (searched by the scripts)
├── assets/                       Golden-path templates, system-spec templates, report template
├── scripts/                      audit.py (quick), probe_run.py, task_run.py
├── evals/                        Test prompts used to evaluate the skill, with small fixture repos
└── tests/                        Regression tests for scripts/ (stdlib only: `python -m unittest discover -s tests`)
```

## Evaluation

On 7 tasks (5 audits, 2 builds) run with and without the skill, the assertion pass rate was 93% vs 41% for audits and 100% vs 61% for builds. Without the skill, builds disabled CI and treated a draft plan as approved.

Assertions saturate on audits, so audits are also scored by defect recall: the share of a verified list of real defects (8–20 per repository) that the report states. Over the latest four audit runs, mean recall was 0.73 with the skill and 0.71 without. With the skill, reports had 0 wrong line citations out of about 115 checked, and found 13 defects that were not on the list before. Each condition was run once, so differences of one or two defects per repository are within run-to-run variation. Runs with the skill take about 1.6× the tokens of runs without it.

Generality was checked on 10 public repositories (Go, Java, .NET, Rust, TypeScript, dbt, Terraform, Helm, docs-only). Stack misdetections went from 8 to 0.

## License

[MIT](LICENSE)
