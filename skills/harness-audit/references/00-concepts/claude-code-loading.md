# Claude Code が何をいつ読み込むか

③読み込みを採点するには、どのファイルがセッションの文脈に入るかを正しく知っておく必要がある。ここに書いたのは 2026-12 時点で公式文書と実測から確かめた内容である。仕様は変わるので、判定に迷ったら `references/90-sources.md` の公式文書を開き直す。

## 読み込みの分類

| 分類 | 何が読み込まれるか | いつ |
|---|---|---|
| 常に | ルートと祖先フォルダの CLAUDE.md、そこから `@import` した文書、`paths:` の無い `.claude/rules/*.md`、ユーザー全体の `~/.claude/CLAUDE.md`。CLAUDE.md が無ければ、代わりにルートと祖先フォルダの AGENTS.md（下の注意点） | セッション開始時 |
| パスが合えば | 子フォルダの CLAUDE.md、`paths:` のある `.claude/rules/*.md`、CLAUDE.md の無い子フォルダの AGENTS.md | そのパスのファイルを読む・書くとき |
| 説明だけ常に | skills と agents の `name` と `description` | 本文は呼ばれたときに読み込まれる |
| リンクをたどれば | 上のどれかからリンクされているだけの文書（`docs/` など） | セッションが自分で開いたときだけ |
| どこからも読まれない | どこからも参照されていない文書 | 読み込まれない |

## 注意点

- AGENTS.md（2026-12 の公式文書）：v2.1.277 以降の Claude Code は、作業フォルダとその祖先に CLAUDE.md・`.claude/CLAUDE.md`・`CLAUDE.local.md` のどれも無いときに限り、AGENTS.md を直接読み込む（既定値 `claude-md-or-agents-md`）。どれか 1 つでもあれば、AGENTS.md は読み込まれず、CLAUDE.md から `@AGENTS.md` で読み込む必要がある。子フォルダの AGENTS.md は、そのフォルダに CLAUDE.md が無く、そのフォルダのファイルを Read したときに読み込まれる。`AGENTS.local.md`・`AGENTS.override.md`・`.agents/` の下は読み込まれない
  - 切り替えは `/config` の Project instructions か、設定ファイルの `pluginConfigs` の `cc-plugin-agents-md@builtin`（v2.1.285 より前は `agents-md@builtin`）の `options.instructionFiles`。値は `claude-md-or-agents-md`（既定）・`claude-md-and-agents-md`（両方。各フォルダで CLAUDE.md の後に AGENTS.md）・`claude-md`・`managed-only`
  - `pluginConfigs` が読まれるのは、ユーザー全体の `~/.claude/settings.json`・`--settings` で渡したファイル・管理設定だけである。リポジトリの `.claude/settings.json` や `settings.local.json` に書いても無視される。リポジトリに書いてあるだけで「両方読み込む設定になっている」と判定しない
  - したがって欠陥になるのは「AGENTS.md だけがある」ことではなく、次の 3 つである。CLAUDE.md と AGENTS.md の両方があるのに `@AGENTS.md` が無く、`claude-md-and-agents-md` も各自のユーザー設定か管理設定に入っていない。チームに v2.1.277 より古い CLI が残っている。どの文書が読み込まれるかを `/context all` で確かめていない
  - どの AI でも共通に読む文書を AGENTS.md にし、Claude Code 固有の設定を CLAUDE.md に書く構成なら、CLAUDE.md の先頭に `@AGENTS.md` を書くのが最もバージョンに左右されない
- 読み込まれても従うとは限らない：CLAUDE.md と規則は、システムプロンプトのあとにユーザーのメッセージとして渡される。公式文書も、厳密に従う保証は無いとしている。必ず守らせたい規則は④（hooks・deny・CI）で止める。①〜③が満点でも④が無い規則は、守られない前提で採点する
- 大きさの上限：子フォルダの CLAUDE.md と、パスが合ったときに読み込まれる規則は、1 ファイルあたり先頭の 40,000 文字（文脈 200K のモデルの場合）しか渡されず、残りは「続きを読む」という注記になる。4 MiB を超えるファイルは読み込まれない。公式文書は CLAUDE.md を 200 行以内にするよう勧めている。大事な規則がファイルの後半にあるなら、③を減点する
- `paths:` の書式：YAML のリストか、カンマ区切りの文字列で glob を書く。パターンは `.claude` を含むフォルダからの相対パスである。YAML として読めない frontmatter は、`paths:` が無いものとして扱われ、常に読み込まれる（範囲を絞るつもりが逆になる）。パスが合った規則が読み込まれるのは、そのファイルを Read・Write・Edit したとき（Bash の `cat`・`head` を含む）である。監査では、`/context all` で実際に読み込まれることを確かめたかを問う。確かめていなければ③は 4 点を上限にする。frontmatter の読み取りエラーは `claude --debug` で見える
- `@import`：相対パスで書き、入れ子は 4 段まで。Windows でもフォルダの区切りは `/` で書く（`\` で書くと読み込まれない）。空白を含むパスは `\` でエスケープする。引用符で囲んだパス、インラインコードやコードブロックの中の `@` は読み込まれない。リポジトリの外を指す import は、初回に承認のダイアログが出る。読み込む先のファイルが無い import にはセッションの中で気づきにくいので、存在を必ず確かめる（`audit.py` の `delivery.imports`）
- skills の description：セッション開始時に読み込まれるのは description（`when_to_use` と合わせて 1,536 文字まで）だけで、本文は呼ばれてから読み込まれる。description が曖昧だと、必要な場面で呼ばれない。`disable-model-invocation: true` の skill は description も文脈に入らず、利用者がコマンドで呼んだときだけ動く。会話の圧縮のあとに付け直される skill は、1 つあたり先頭の 5,000 トークン（合計 25,000 トークン）だけなので、長い SKILL.md の後半の規則は圧縮後に消えることがある
- 読み込みを確かめる方法：`/context all` の Memory files に、読み込まれた CLAUDE.md と規則が並ぶ（`/memory` はファイルを開いて編集するためのもの）。`InstructionsLoaded` hook を使うと、どの文書がなぜ読み込まれたかを記録できる。`/doctor prompt-audit`（v2.1.283 以降）は、CLAUDE.md・AGENTS.md・規則・skills・agents の古い内容や食い違いを点検する

以下の判定例は目安である。境界の例では、チームの規模・開発の段階・違反したときのリスクで判断が変わる場面を示している。

#### 判定例（`paths:` が実際に読み込まれるか）
- 合格：`.claude/rules/terraform.md` に `paths:` が YAML のリスト（`- "infra/**/*.tf"`）で書かれ、監査で `infra/main.tf` を開いたあとの `/context all` にこの規則が出た → ③は 5 点まで付けられる。
- 不合格：frontmatter の閉じの `---` が抜けていて YAML として読めず、`infra/` と関係のない作業でも毎回読み込まれている → 範囲を絞るという意図が働いていないので、③は 1〜2 点にする。文脈も無駄に使う。
- 境界：書式は公式文書どおりだが、`/context all` で確かめていない → ③は 4 点を上限にする。数分で確かめられるので、監査の中で確かめるよう利用者に提案するのが効率的である。

#### 判定例（`@import` で読み込む文書があるか）
- 合格：CLAUDE.md の `@AGENTS.md` と `@docs/conventions.md` の両方がリポジトリにある → 合格。
- 不合格：CLAUDE.md の `@docs/backend-rules.md` が、`docs/rules/backend.md` に移動したあと直されていない → 不合格。セッションの中では気づきにくく、規則が届かないまま作業が進む。
- 不合格：CLAUDE.md に `@docs\conventions.md` と `\` で書いてある → 不合格。Windows でも読み込まれない。
- 境界：`@~/.claude/team-rules.md` のようにリポジトリの外を指している → 各自の環境に依存する。全員が同じファイルを配っている小さなチームなら合格寄り、外部の協力者がいるなら不合格寄りと見る。

## hooks が使えない環境

組織の管理設定 `allowManagedHooksOnly` によって、リポジトリやユーザーの hooks が実行されない環境がある。このとき `.claude/settings.json` に `hooks` を書いても実行されない。`disableAllHooks` は管理設定に限らずどの設定ファイルにも書け、リポジトリの `.claude/settings.json` や `settings.local.json` に書けば、そのリポジトリの hooks が止まる（管理設定の hooks は、管理設定に `disableAllHooks` があるときだけ止まる）。`audit.py` はリポジトリの設定ファイルのこの値も見る。管理設定はサーバー側にあって手元から見えないことがあるので、`audit.py` は手元の管理設定ファイルを探し、見つからなければ「不明」と出す。hooks が無効だと利用者が分かっているなら、`harness-audit.toml` に `hooks_blocked = true` と書いてもらう。

#### 判定例（hooks を④に数えるか）
- 合格（数える）：`audit.py` が手元の管理設定ファイルを見つけ、hooks を制限する設定が無いと分かった。さらに `.claude/settings.json` の PreToolUse hook が実際にコマンドを止めたことを監査で確かめた → hooks の分を④に数えてよい。
- 不合格（数えない）：`harness-audit.toml` に `hooks_blocked = true` がある → hooks の分は数えず、代わりの手段だけで採点する。
- 境界：`audit.py` が「不明」と出した → hooks を数えずに採点し、報告に「hooks が有効なら④は○点」と両方の点を書くことが多い。本番の破壊につながる操作を hooks だけで止めているなら、「不明」の段階でも代わりの手段を勧める。

hooks の代わりになる手段は次のとおり。④自動検査はこれらで採点する。

| 手段 | 強さ | 注意 |
|---|---|---|
| `permissions.deny` | 強い（その形のコマンドは必ず拒否される） | 前方一致なので、空白の違い・複合コマンド・環境変数を前に付けた形は拒否できない |
| git hooks（pre-commit・husky・lefthook・`core.hooksPath`） | 中（手元でコミットするときに止まる） | 各自がインストールしないと動かない。`--no-verify` で回避できるので、deny と CI で補う |
| CI の必須チェック | 強い（マージを止める） | CI の定義とリモートの種類が合っていないと動かない |
| 規則や skill の最後の手順に「この検査を実行する」と書く | 弱い（セッションが従うかどうかによる） | 完了の定義（Definition of Done）として 1 つのコマンドにまとめると従いやすい |

#### 判定例（代わりの手段を④の強制と見るか）
- 合格（`permissions.deny`）：`"deny": ["Bash(terraform apply:*)", "Bash(terraform destroy:*)"]` があり、CI でも apply は main への merge 後だけ → 強制と見る。deny で直接の実行を止め、すり抜ける形は CI で止めている。
- 不合格（`permissions.deny`）：`"deny": ["Bash(dbt run --target prod)"]` だけ → 強制としては弱い。`dbt run  --target prod`（空白 2 つ）や `DBT_TARGET=prod dbt run` は止まらない。
- 境界（`permissions.deny`）：deny は素直な形だけだが、本番の認証情報が手元に無く、実行しても失敗する → 実害が小さいので、deny だけでも強制と見てよいことが多い。認証情報を手元に置く運用に変わるなら見直す。
- 合格（git hooks）：`lefthook.yml` で `ruff check` と `gitleaks` を実行し、`make setup` がインストールまで行い、CI でも同じ検査をする → 強制と見る。
- 不合格（git hooks）：`.husky/pre-commit` はあるが `package.json` に `prepare` が無く、インストールの手順もどこにも書いていない → 強制とは見ない。各自の手元で動いていない可能性が高い。
- 境界（git hooks）：pre-commit だけで、CI に同じ検査が無い → 2〜3 人のチームで全員がインストール済みなら中程度の強制と見てよい。`--no-verify` で回避できるので、秘密情報の混入のようにリスクの高い検査なら CI にも入れるよう勧める。
- 合格（CI の必須チェック）：`.github/workflows/ci.yml` の `sqlfluff lint` が、ブランチ保護で必須チェックになっている → 強制と見る。
- 不合格（CI の必須チェック）：`azure-pipelines.yml` だけがあり、リモートは GitHub → 動いていないので強制と見ない。
- 境界（CI の必須チェック）：CI は動くが必須チェックになっていない → マージは止まらないので、強制としては弱いと見ることが多い。1 人で開発していて失敗したままマージしない運用なら、実質的には強制に近いと書き添えてよい。
- 合格（規則に検査の実行を書く）：AGENTS.md の完了の定義に「`make check` が合格してから完了とする」とあり、`make check` に lint・型・テストがまとまっていて、さらに CI でも同じ `make check` を実行している → 強制と見る（CI の分）。
- 不合格（規則に検査の実行を書く）：`.claude/rules/react.md` に「終わったら ESLint と型チェックと Vitest を実行する」とだけあり、CI は無い → 強制とは見ない。セッションが従うかどうかに任されている。
- 境界（規則に検査の実行を書く）：完了の定義に `make check` の 1 コマンドがあり、probe でも 10 セッション中 9 が実行していた → 強制ではないが、④に部分点を付けてよいことが多い。違反したときの影響が小さい規則（書式など）なら、これで十分と助言してもよい。

## 新しいセッションの作り方（probe・task）

- `claude -p` で起動する。`--setting-sources project,local` を付けると、ユーザー全体の設定を読み込まない。ただし、ユーザー全体の `~/.claude/CLAUDE.md` は読み込まれる（2026-12-15、CLI 2.1.314 で実測）。バージョンによって違いうるので、`context-freshness` の質問で毎回確かめる（`../10-modes/probe.md`）
- `--bare` は CLAUDE.md・自動メモリ・hooks・skills・サブエージェント・MCP の読み込みを止める。ハーネスの効果を測る目的には使わない
- `claude -p` では、JSON として読めない設定ファイルや型の合わない設定ファイルは、ファイルごと無視される。hooks も権限の規則もサンドボックスの設定も適用されない（対話のセッションならエラーの画面が出る）。probe・task の前に `claude doctor` で、どの設定ファイルが無視されたかを確かめる
- ハーネスを外して比べる（アブレーション）ときは、対象のコピーから AGENTS.md・CLAUDE.md・`.claude/rules/` などを消し、同じ質問や課題を実行する。`scripts/probe_run.py --ablate` と `scripts/task_run.py --ablate` がこれを行う
