# 出典

判定の基準に使った資料。仕様が変わりうるもの（Claude Code の挙動）は、判定に迷ったら開き直す。取得日は 2026-12。

## Claude Code とハーネス

- Claude Code — Memory（CLAUDE.md・rules・AGENTS.md・`paths:`・`@import`）：https://code.claude.com/docs/en/memory
- Claude Code — Best practices：https://code.claude.com/docs/en/best-practices
- Claude Code — Skills：https://code.claude.com/docs/en/skills
- Claude Code — Subagents：https://code.claude.com/docs/en/sub-agents
- Claude Code — Settings・Permissions：https://code.claude.com/docs/en/settings ・ https://code.claude.com/docs/en/permissions
- Claude Code — Headless（`claude -p`）：https://code.claude.com/docs/en/headless
- `paths:` の書式で読み込まれないという報告（GitHub issue #17204。2026-12 の公式文書は、YAML のリストとカンマ区切りの文字列の両方を正式な書式としている）：https://github.com/anthropics/claude-code/issues/17204
- Claude Code — Hooks（`disableAllHooks`・`InstructionsLoaded`）：https://code.claude.com/docs/en/hooks ・ https://code.claude.com/docs/en/hooks-guide
- Claude Code — CLI reference（`--bare`・`--setting-sources`）と Commands（`/context`・`/doctor`）：https://code.claude.com/docs/en/cli-reference ・ https://code.claude.com/docs/en/commands
- Claude Code — Output styles（`keep-coding-instructions`）：https://code.claude.com/docs/en/output-styles
- OpenAI — Harness engineering（エントリーポイントの文書は目次に徹し、リンターのメッセージに直し方を書く）：https://openai.com/index/harness-engineering/
- Birgitta Böckeler — Harness engineering（ガイドとセンサー、速い検査と遅い検査）：https://martinfowler.com/articles/harness-engineering.html
- Anthropic — Effective harnesses for long-running agents：https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents
- AGENTS.md：https://agents.md/
- Claude Code — Settings の全キー（`permissions.denyInsteadOfPrompting`・`blockReadsOutsideWorkingDirectories` など）：https://code.claude.com/docs/en/settings-reference
- Claude Code — Managed settings：https://code.claude.com/docs/en/managed-settings
- Claude Code — MCP：https://code.claude.com/docs/en/mcp
- Claude Code — Plugins：https://code.claude.com/docs/en/plugins/overview
- Claude Code — Output styles：https://code.claude.com/docs/en/output-styles
- Claude Code — Sandboxing：https://code.claude.com/docs/en/sandboxing
- Claude Code — Tools reference（Git Bash がある Windows では `Bash` の deny で PowerShell ツールが無効になる。`PowerShell(...)` の規則）：https://code.claude.com/docs/en/tools-reference ・ https://code.claude.com/docs/en/permissions

## 依存と CI の取得元・外部の内容

- GitHub — Security hardening for GitHub Actions（actions をコミット SHA で固定する）：https://docs.github.com/en/actions/security-for-github-actions/security-guides/security-hardening-for-github-actions
- GitHub — Workflow syntax（`permissions`・`timeout-minutes`）：https://docs.github.com/en/actions/writing-workflows/workflow-syntax-for-github-actions
- uv — Locking and syncing（`--locked`・`--frozen`）：https://docs.astral.sh/uv/concepts/projects/sync/
- pnpm — install（`--frozen-lockfile`。CI では既定で有効）：https://pnpm.io/cli/install
- npm — npm ci：https://docs.npmjs.com/cli/v10/commands/npm-ci
- gitleaks（`[[allowlists]]` の `paths`）：https://github.com/gitleaks/gitleaks
- MCP — Security best practices（手元で動かす MCP サーバーは、取得して実行するプログラムである）：https://modelcontextprotocol.io/specification/draft/basic/security_best_practices
- Simon Willison — The lethal trifecta for AI agents：https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/

## コメント

- Google — What to look for in a code review（Comments）：https://google.github.io/eng-practices/review/reviewer/looking-for.html
- Google C++ Style Guide（Comments・TODO Comments）：https://google.github.io/styleguide/cppguide.html#Comments
- Google Python Style Guide（3.8.5 Block and Inline Comments・3.12 TODO Comments）：https://google.github.io/styleguide/pyguide.html#385-block-and-inline-comments
- PEP 8（Comments）：https://peps.python.org/pep-0008/#comments
- Linux kernel coding style（8) Commenting）：https://www.kernel.org/doc/html/latest/process/coding-style.html#commenting
- Go Code Review Comments（Comment Sentences・Doc Comments）：https://go.dev/wiki/CodeReviewComments
- Robert C. Martin『Clean Code』4 章 Comments（Journal Comments・Attributions and Bylines・Commented-Out Code）。要約：https://www.informit.com/articles/article.aspx?p=1323427
- ruff — ERA001 commented-out-code：https://docs.astral.sh/ruff/rules/commented-out-code/ ・ TD003 missing-todo-link：https://docs.astral.sh/ruff/rules/missing-todo-link/

## 書き方の規則（言語に依存しない観点）

- Google Python Style Guide — 2.4 Exceptions（すべてを受ける except を使わない・try の中を小さく）、2.5 Mutable Global State、2.12 Default Argument Values、3.16 Naming：https://google.github.io/styleguide/pyguide.html
- Go Code Review Comments — Handle Errors（`_` で捨てない）、Indent Error Flow（異常を先に処理する）、In-Band Errors、Variable Names：https://go.dev/wiki/CodeReviewComments
- .NET Framework Design Guidelines — Exception Throwing（エラーコードを返さない・通常の分岐に例外を使わない・公開メンバーの例外を文書にする）：https://learn.microsoft.com/en-us/dotnet/standard/design-guidelines/exception-throwing
- Rust API Guidelines — C-GOOD-ERR・C-FAILURE・C-CASE・C-CONV：https://rust-lang.github.io/api-guidelines/checklist.html
- TypeScript — `strict` と `noUncheckedIndexedAccess`：https://www.typescriptlang.org/tsconfig/#strict
- OWASP Logging Cheat Sheet — 構造化した形式・レベルの使い分け・記録してはいけない値：https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html
- Martin Fowler — FlagArgument：https://martinfowler.com/bliki/FlagArgument.html ・ CommandQuerySeparation：https://martinfowler.com/bliki/CommandQuerySeparation.html
- Refactoring.guru — コードの臭いの一覧：https://refactoring.guru/refactoring/smells ・ Speculative Generality：https://refactoring.guru/smells/speculative-generality
- SonarSource — Clean Code の属性（Consistency・Intentionality・Adaptability・Responsibility）：https://docs.sonarsource.com/sonarcloud/improving/clean-code/definition.md 。現行の SonarQube Server は 3 つのソフトウェア品質（Security・Reliability・Maintainability）に移っている
- ISO/IEC 25010 — 保守性の副特性（Modularity・Reusability・Analysability・Modifiability・Testability）：https://iso25000.com/en/iso-25000-standards/iso-25010?start=5
- GitClear — AI Assistant Code Quality 2025（コピーして貼った行の増加と、移動・整理の減少。コード分析の製品を売る会社の報告）：https://www.gitclear.com/ai_assistant_code_quality_2025_research
- 各リンターの規則一覧（規則 ID の実在はここで確かめる）：ruff https://docs.astral.sh/ruff/rules/ ・ typescript-eslint https://typescript-eslint.io/rules/ ・ golangci-lint https://golangci-lint.run/usage/linters/ ・ clippy https://rust-lang.github.io/rust-clippy/master/ ・ detekt https://detekt.dev/docs/rules/ ・ Checkstyle https://checkstyle.org/checks.html

## アーキテクチャと設計判断

- Neal Ford ほか『Building Evolutionary Architectures』（fitness function：アーキテクチャの規則をテストとして実行する）
- ADR：https://adr.github.io/
- C4 model：https://c4model.com/
- Spotify — Golden paths：https://engineering.atspotify.com/2020/8/how-we-use-golden-paths-to-solve-fragmentation-in-our-software-ecosystem
- Backstage Software Templates：https://backstage.io/docs/features/software-templates/
- ThoughtWorks Technology Radar：https://www.thoughtworks.com/radar
- import-linter：https://github.com/seddonym/import-linter

## 構成

- Kent C. Dodds — Colocation：https://kentcdodds.com/blog/colocation
- Go blog — Package names（`util`・`common` を避ける）：https://go.dev/blog/package-names
- HashiCorp — Terraform style guide：https://developer.hashicorp.com/terraform/language/style

## 非機能要件

- Google SRE book — Service Level Objectives：https://sre.google/sre-book/service-level-objectives/
- Google SRE workbook — Implementing SLOs：https://sre.google/workbook/implementing-slos/
- Google SRE workbook — Error budget policy：https://sre.google/workbook/error-budget-policy/
- Google SRE workbook — Alerting on SLOs：https://sre.google/workbook/alerting-on-slos/
- AWS Well-Architected — Reliability pillar：https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/welcome.html
- OpenSLO：https://openslo.com/
- ISO/IEC 25010（製品品質モデル）：https://iso25000.com/index.php/en/iso-25000-standards/iso-25010
- k6 — Thresholds：https://grafana.com/docs/k6/latest/using-k6/thresholds/
- Spectral — Custom rulesets：https://github.com/stoplightio/spectral/blob/develop/docs/guides/4-custom-rulesets.md

## 変更の仕様・ブランチ・コミット・PR

2026-12 に各ページを開いて確かめた。ツールのバージョンとコマンドの名前は変わりやすいので、使う前に最新のバージョンを確かめる。

- OpenSpec（2.x、`docs/concepts.md`・`docs/cli.md`・`docs/writing-specs.md`）：https://github.com/Fission-AI/OpenSpec
- OpenSpec — 2.x への移行：https://openspec.dev/docs/upgrade-to-2
- GitHub Spec Kit（1.5、`templates/spec-template.md`・`docs/integrations/claude.md`）：https://github.com/github/spec-kit
- Kiro — Specs：https://kiro.dev/docs/specs/
- Kiro — Steering：https://kiro.dev/docs/steering/
- Alistair Mavin — EARS（要件の 5 つの型）：https://alistairmavin.com/ears/
- Birgitta Böckeler — Understanding Spec-Driven-Development（過剰な仕様・レビューの負担・仕様に従わない AI）：https://martinfowler.com/articles/exploring-gen-ai/sdd-3-tools.html
- Thoughtworks Technology Radar — Spec-driven development：https://www.thoughtworks.com/radar/techniques/spec-driven-development
- Conventional Commits 1.0.0：https://www.conventionalcommits.org/en/v1.0.0/
- commitlint — Local setup・CI setup：https://commitlint.js.org/guides/local-setup.html ・ https://commitlint.js.org/guides/ci-setup.html
- Chris Beams — How to Write a Git Commit Message：https://cbea.ms/git-commit/
- Git — SubmittingPatches：https://git-scm.com/docs/SubmittingPatches
- Linux kernel — Submitting patches（Describe your changes）：https://docs.kernel.org/process/submitting-patches.html
- Git — git-interpret-trailers：https://git-scm.com/docs/git-interpret-trailers
- GitHub — Creating a commit with multiple authors：https://docs.github.com/en/pull-requests/committing-changes-to-your-project/creating-and-editing-commits/creating-a-commit-with-multiple-authors
- GitHub — Creating a pull request template：https://docs.github.com/en/communities/using-templates-to-encourage-useful-issues-and-pull-requests/creating-a-pull-request-template-for-your-repository
- GitLab — Description templates：https://docs.gitlab.com/user/project/description_templates/
- amannn/action-semantic-pull-request：https://github.com/amannn/action-semantic-pull-request
- Danger JS：https://danger.systems/js/
- Google eng-practices — Writing good CL descriptions：https://google.github.io/eng-practices/review/developer/cl-descriptions.html
- Google eng-practices — Small CLs：https://google.github.io/eng-practices/review/developer/small-cls.html
- Conventional Branch 1.0.0（`<種類>/<説明>`）：https://conventional-branch.github.io/
- AWS Well-Architected DevOps Guidance — DL.SCM.2 Keep feature branches short-lived：https://docs.aws.amazon.com/wellarchitected/latest/devops-guidance/dl.scm.2-keep-feature-branches-short-lived.html
- Atlassian — Trunk-based development：https://www.atlassian.com/continuous-delivery/continuous-integration/trunk-based-development
- GitHub — Available rules for rulesets（linear history・ブランチの作成の制限）：https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets
- GitHub — Managing the automatic deletion of branches：https://docs.github.com/en/enterprise-cloud@latest/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-the-automatic-deletion-of-branches
- Probot Settings（`.github/settings.yml` の `delete_branch_on_merge`）：https://github.com/apps/settings
- GitLab — Merge methods（fast-forward・semi-linear）：https://docs.gitlab.com/user/project/merge_requests/methods/
- GitLab — Project settings（Delete source branch を既定にする）：https://docs.gitlab.com/user/project/settings/
- GitLab — Squash and merge：https://docs.gitlab.com/user/project/merge_requests/squash_and_merge/
- GitLab — Push rules（ブランチ名の正規表現。Premium 以上）：https://docs.gitlab.com/user/project/repository/push_rules/
