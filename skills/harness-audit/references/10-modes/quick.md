# quick：静的監査

スクリプトで機械的に集められるものを集め、それを根拠に採点表を作る。`claude -p` は起動しないので費用は小さい。

## 1. スクリプトを実行する

```
python <スキル>/scripts/audit.py quick <対象リポジトリ> --out <作業フォルダ>
```

| 引数 | 意味 |
|---|---|
| `--config <toml>` | 設定ファイル。省略すると対象のルートの `harness-audit.toml` を探し、無ければ既定値 |
| `--out <dir>` | `result.json` と `report-draft.md` を書く場所。対象リポジトリの外にする |
| `--max-list <n>` | 一覧の表示件数の上限（既定 30）。`result.json` には全件を書く |
| `--purpose <目的>` | リポジトリの目的（`web-service`・`iac-module` など。複数可）。目的に合わない期待を「－」にする |
| `--print <キー>` | `result.json` のうち、そのキーの部分だけを表示する（例：`enforcement.done_command`） |

## 2. `result.json` の読み方

| キー | 中身 | 使う段 |
|---|---|---|
| `inventory` | エントリーポイント・規則・skills・agents・設定・git hooks・CI・ゲートの一覧 | 全体 |
| `delivery.always_loaded` | 常に読み込まれる文書と合計行数 | ③ |
| `delivery.imports` | `@import` の一覧と、読み込む先が存在するか。`backslash: true` は区切りが `\` で読み込まれない import、`too_deep: true` は 4 段を超えて読み込まれない import | ③ |
| `delivery.rules_paths` | `.claude/rules` の `paths:` と、一致するファイルの数（0 件なら、その規則は読み込まれない） | ③ |
| `delivery.hops` | 文書ごとに、エントリーポイントからリンクを何回たどれば開けるか。`null` はどこからも読まれない | ③ |
| `delivery.budgets` | 行数の予算を超えた文書 | ③ |
| `delivery.broken_links` | リンク先が存在しないリンク | ①③ |
| `clarity.ambiguous` | 文書ごとの曖昧な語の数と出現箇所 | ① |
| `clarity.rule_ids` | 規則 ID の数、必須の印が付いた ID、複数のファイルで定義されている ID | ①④ |
| `clarity.examples` | 規則文書ごとの例の数 | ① |
| `enforcement.gates` | ゲートのスクリプトと、どこから呼ばれているか。呼ばれていないものは `unreferenced` | ④ |
| `enforcement.ci` | CI の定義と、リモートの種類との整合 | ④ |
| `enforcement.git_hooks` | git hooks の定義と、この手元でインストール済みか。pre-commit は種類（`pre-commit`・`commit-msg`・`pre-push` など）ごとに `pre_commit_installed_types` で示す。`pre_commit_stages_not_installed_by_default` に出た種類は、フックの `stages` にあるのに `default_install_hook_types` に無いので、`pre-commit install -t <種類>` を別に実行しない限り動かない | ④ |
| `pitfalls.rules_uncovered` | `paths` 付きの規則が狙う拡張子のファイルのうち、どの規則にも当てはまらないもの（ルートの `main.tf` など） | ③ |
| `pitfalls.deny_gaps` | deny で片方だけ止めている操作の組（`terraform apply` と `destroy` など）と、PowerShell ツールを有効にしているのに `PowerShell(...)` の deny が無いこと | ④ |
| `pitfalls.lockfile_flags` | lock ファイルを守らせない依存の導入（`uv sync`・`pnpm install`・`npm install` に `--locked` などが無い行） | ④ |
| `pitfalls.ci_actions` | コミット SHA で固定していない `uses:`・先頭に `permissions:` の無いワークフロー・`timeout-minutes` の無いジョブ・`pull_request_target` | ④ |
| `pitfalls.mcp_unpinned` | `.mcp.json` のバージョンを固定していないサーバーと、`env` に直接書いた秘密情報らしい値 | ④ |
| `pitfalls.secret_allowlist` | 秘密情報のスキャナーが検査から外しているパス | ④ |
| `complexity.always_loaded_statements` | 常に読み込まれる文書にある規則の文の数（箇条書きの項目と表の行）と、目安（`budgets.always_loaded_rules`、既定 150）を超えたか | ③ |
| `complexity.exception_heavy`・`deep_nesting` | 規則の 5 つに 1 つ以上が例外や条件（「ただし」「を除き」「unless」）を含む文書と、箇条書きが 4 段以上の文書 | ① |
| `complexity.near_duplicates` | 言い回しが似た規則の組（文字の 3-gram の重なりが 0.6 以上）。別のファイルにある組を先に出す。値だけ違う組は食い違いの疑い | ① |
| `complexity.stale_refs` | ハーネスの文書がバッククォートで指すのに、リポジトリに無いファイル・フォルダ | ① |
| `complexity.dead_rule_paths` | `paths` の glob がどのファイルにも当てはまらない規則（全部当てはまらなければ、その規則は読み込まれない） | ③ |
| `enforcement.claude_settings` | `permissions` と `hooks`、管理設定で hooks が無効か | ④ |
| `enforcement.must_coverage` | 必須の規則のうち、ID がゲート・CI・台帳の `sensor` 欄に出てくるものの割合（推定） | ④⑤ |
| `enforcement.fix_messages` | 失敗メッセージに直し方を書いているゲートの割合（推定） | ④ |
| `measure.measurement` | 基準値・許可リスト・例外・カバレッジの下限などのファイル | ⑤ |
| `measure.nfr` | 仕様の中の SLO・可用性などの記述と、監視・負荷試験のコード | spec |
| `stacks` | 検出したスタックと、スタックごとに期待する仕組みが見つかったか | 行の決定 |

一部だけを見たいときは `--print <キー>`（例：`--print enforcement.done_command`、`--print measure.nfr`）で表示する。自分で表示用の 1 行のコードを書くと、Windows の cp1252 のコンソールで `UnicodeEncodeError` になることが多い。書くときは `PYTHONIOENCODING=utf-8` を付ける。

`enforcement.must_coverage` は、ID がゲート・CI・台帳に出てくるかで数える。リンターの設定（ruff の `select = [...]` など）で検査している必須規則は ID が出てこないので数えられず、実際より低く出ることが多い。0 に近い値が出たら、リンターの設定と規則の対応を開いて確かめる。

## 3. スクリプトの結果を確かめる

スクリプトは推定を含む。採点に使う前に、次を自分で確かめる。所見が本物か誤検知かを決めるとき、下の判定例を目安にする。例は典型を示すもので、対象の事情（チームの規模・開発の段階・事故の影響）が違えば、その事情を根拠に書いて判断を変えてよい。

### `unreferenced` のゲート

別名や、ワイルドカードで一括実行されていないか（`for f in scripts/checks/*.py` など）。

#### 判定例
- 合格（所見は本物）：`scripts/checks/check_naming.py` が `unreferenced`。`grep -rn "check_naming\|scripts/checks" .github/ Makefile .pre-commit-config.yaml` で何も出ず、最終更新は 14 か月前 → 本物。④は 1 点にし、「存在するが実行されていない」と書く。
- 不合格（誤検知）：`check_naming.py` が `unreferenced` だが、`Makefile` の `check:` が `for f in scripts/checks/*.py; do python $$f; done` で、CI は `make check` を実行している → 誤検知。所見から外し、付録に「ワイルドカードで実行」と書く。
- 境界：ワイルドカードで実行されているが、そのジョブは `if: github.ref == 'refs/heads/release'` で release ブランチの CI だけで動く → 本物として扱い、④は 2〜3 点。呼ばれているかではなく、通常の PR で失敗させられるかで線を引くことが多い。リリースの前にしか使わない検査（ライセンスの確認など）なら、release の CI だけで十分なので、4 点にしてよい。

### `hops` が `null` の文書

skill の手順やサブエージェントの定義から読まれていないか。

#### 判定例
- 合格（所見は本物）：`docs/rules/sql-style.md` が `null`。`grep -rn "sql-style" .claude/ AGENTS.md CLAUDE.md` で何も出ない → 本物。③は 1 点。
- 不合格（誤検知）：`docs/rules/sql-style.md` が `null` だが、`.claude/skills/new-table/SKILL.md` の手順 2 に「`docs/rules/sql-style.md` を開く」とある → 誤検知。skill が起動したときだけ読まれるので、③は 2〜3 点の範囲で採点する。
- 境界：`.claude/agents/reviewer.md` だけが参照していて、レビュー用のサブエージェントは CLAUDE.md で「PR の前に起動する」と指示されている → 読まれる経路はあるが、作業中のセッションは読まない。③は 2 点にすることが多い。書く時点で読まれるかどうかで線を引く。ただし規則が「レビューで直せば十分」な種類（表記のゆれなど）なら、レビューの時点で読まれる設計は妥当で、3 点にしてもよい。

### `must_coverage`

ID が出てくるだけで実際には検査していない、ということはないか。数件を開いて確かめる。

#### 判定例
- 合格（所見は本物）：`must_coverage` が 0.8。必須の ID から 5 件を選んで開くと、5 件とも `scripts/checks/` に ID 名の関数があり、違反時に終了コード 1 を返す → 値をそのまま使う。
- 不合格（誤検知）：`must_coverage` が 0.9 だが、ID が出てくるのは `docs/rules-index.md` の台帳だけで、検査欄には「レビューで確認」と書いてある → 実際の割合は 0。値を使わず、開いて数えた割合を書く。
- 境界：5 件中 3 件は検査があり、2 件はゲートのコメントに ID が書いてあるだけ → 開いた件数の割合（60%）で報告し、推定の値と違うことを書く。サンプルが 5 件より少なければ、割合ではなく件数で書く。検査の無い 2 件が「レビューで確認」で十分な規則なら、それを分母から外して報告する判断もある。外したときは理由を書く。

### `ci.platform_mismatch`

ミラーリングなど、別の経路で CI が動いていないか。

#### 判定例
- 合格（所見は本物）：`.github/workflows/` があるが、`git remote -v` は GitLab だけを指し、`.gitlab-ci.yml` は無い → 本物。CI の定義は動いていないので、④は CI の分を数えない。
- 不合格（誤検知）：remote は GitLab だが、GitLab のプロジェクト設定で GitHub へミラーしていて、GitHub の Actions に直近 1 週間の実行履歴がある → 誤検知。実行履歴の URL か日時を根拠に書く。
- 境界：ミラーはあるが、Actions の最後の実行が 4 か月前 → 動いていると確かめられないので、本物として扱うことが多い。利用者に確認するまでは④を 3 点程度に抑える。4 か月の間にコミットがほとんど無い保守段階のリポジトリなら、実行が無いのは当然なので、手元で 1 回 CI と同じコマンドを実行して確かめれば十分である。

### ゲートに違反を入れて確かめる

スクリプトは、ゲートが定義され、どこから呼ばれているかまでしか分からない。違反を止めるかは、実行してみないと分からない。対象をスクラッチパッドにコピーし（対象そのものには何も入れない）、ゲートごとに違反を 1 つ入れて、CI と同じ形で実行する。入れる違反の例：gitignore された `.env` に秘密情報の形の文字列、大きなファイル、規則に反するコミットメッセージ、層をまたぐ import。止まったか、止まりすぎたか（違反でないものまで止めたか）を記録する。

入れる前に、各ゲートの定義を引数まで読む。pre-commit のフックやラッパーのスクリプトには、引数が無いと実際には何も検査しないものがある。`check-merge-conflict` は `--assume-in-merge` が無いとマージ中しか検査せず、`check-added-large-files` は `--enforce-all` が無いと `--all-files` で既存のファイルを見ない。フックを自前のスクリプト（`tools/scripts/*.py` など）から呼んでいるときは、そのスクリプトが渡す引数を読む。

時間が限られるなら、秘密情報・本番の操作・完了の定義のコマンドに関わるゲートから確かめる。確かめていないゲートの④は 3 点前後までにし、根拠に「違反を入れて確かめていない」と書く。

#### 判定例
- 合格：コピーで `src/api/` から `src/infra/db.py` を直接 import する 1 行を入れ、`task verify` を実行したら `check_layers.py` が `[ARCH-002]` で失敗し、直し方も出た → ④の「検出する」は合格。入れた違反と出たメッセージを付録に書く。
- 不合格：コピーで 6 MB のファイルを入れて `pre-commit run --all-files` を実行したら、`check-added-large-files` が何も言わなかった（`--enforce-all` が無く、`--all-files` では既存のファイルを見ない）→ 不合格。定義を読んだだけで付けた点を下げる。
- 不合格：pre-commit-hooks の検査をまとめて呼ぶスクリプトが `check-merge-conflict` を引数なしで呼んでいる。コピーのファイルに `<<<<<<< HEAD` の行を入れて完了の定義のコマンドを実行したら通った → 不合格。この検査は通常のコミットでは一度も動かない。確かめた欠陥の一覧に、スクリプトの該当行と一緒に書く。
- 不合格（報告の誤り）：`task verify` が呼ぶ `pre-commit run --all-files` が、フックの環境を作る段階で失敗した。代わりに sqlfluff を別のテンプレートの設定で直接実行し、出た違反を「pre-commit が止める違反」として書いた → 誤り。フックの `files` の範囲と設定が違うので、ゲートが実際に見ないファイルの違反が混ざり、設定の誤りも隠れる。「環境の作成で失敗し、実行できなかった」と書き、④は 3 点前後までにする。
- 境界：コミットメッセージの検査は `commit-msg` の hook で、CI には同じ検査が無い。コピーで `git commit -m "fix"` を実行したら止まった → 手元で hook を入れた人のコミットは止まるが、入れていない人と CI では止まらない。④は 2〜3 点にし、CI でも同じ検査をする案を書くことが多い。

## 4. 採点する

`report-draft.md` の採点表に、点と根拠を書き込む。手順は SKILL.md の手順 3〜5。

### ハーネスがほとんど無いとき

③がほぼ全行で 0〜1 点なら、セルごとに 0 と 1 を並べても、利用者が次に何をすればよいかは分からない。行ごとに 1 行の所見（例：「Backend × テスト：規則もゲートも無い。`pytest` は手で実行するだけ」）で済ませ、改善案は build の形で出す（`../40-build/golden-path.md` の「最小構成から始める」）。

リポジトリが自分のハーネスの計画（構築の計画書・ADR・決定の記録）を持っているときは、テンプレートを上から重ねる案を出さない。その計画に従い、計画のうち最小限のエントリーポイント（完了の定義のコマンド・AGENTS.md）を先に作るよう勧める。計画とこのスキルの考え方が違っていても、計画が一貫していれば計画を尊重する。

コードがまだ無く計画だけのシードやテンプレートでは、スタックが検出されず、予定のスタックの行が出ない。`harness-audit.toml` に `[stacks] declared = [...]` を書くと、コードが無くても予定のスタックの行を作る。目的は `[purpose] kind` か `--purpose` で渡す。

#### 判定例
- 合格：AGENTS.md も CLAUDE.md も無く、CI は lint だけで、③が全行 0 点 → 15 行を行ごとに 1 行で書き、改善案は「完了の定義のコマンド・AGENTS.md・`permissions.deny`・CI」の 4 つにした → 合格。利用者は次の 1 日でやることが分かる。
- 不合格：同じリポジトリで 15 行 × 5 列のセルを全部採点し、半分が 0〜1 点の表を報告の中心にした → 不合格寄り。読む量に対して、次にやることが見えない。
- 境界：`docs/plans/0001-harness.md` に構築の計画があり、まだ実装されていない → 計画の順序に従い、計画の最初の項目のうち完了の定義と AGENTS.md を前倒しする案を出すことが多い。計画が古く、いまのスタックと合わなくなっていれば、そのことを所見に書き、計画を直すか利用者に聞く。
