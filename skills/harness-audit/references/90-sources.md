# 出典

判定の基準に使った資料。仕様が変わりうるもの（Claude Code の挙動）は、判定に迷ったら開き直す。取得日は 2026-12。

## Claude Code とハーネス

- Claude Code — Memory（CLAUDE.md・rules・AGENTS.md・`paths:`・`@import`）：https://code.claude.com/docs/en/memory
- Claude Code — Best practices：https://code.claude.com/docs/en/best-practices
- Claude Code — Skills：https://code.claude.com/docs/en/skills
- Claude Code — Subagents：https://code.claude.com/docs/en/sub-agents
- Claude Code — Settings・Permissions：https://code.claude.com/docs/en/settings ・ https://code.claude.com/docs/en/permissions
- Claude Code — Headless（`claude -p`）：https://code.claude.com/docs/en/headless
- `paths:` の書式で読み込まれないという報告（GitHub issue #17204）：https://github.com/anthropics/claude-code/issues/17204
- OpenAI — Harness engineering（エントリーポイントの文書は目次に徹し、リンターのメッセージに直し方を書く）：https://openai.com/index/harness-engineering/
- Birgitta Böckeler — Harness engineering（ガイドとセンサー、速い検査と遅い検査）：https://martinfowler.com/articles/harness-engineering.html
- Anthropic — Effective harnesses for long-running agents：https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents
- AGENTS.md：https://agents.md/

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
