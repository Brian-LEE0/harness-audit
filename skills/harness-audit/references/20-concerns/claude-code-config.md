# Claude Code の設定

Claude Code の設定ファイルと拡張（settings・読み込む指示ファイルの選択・skills・サブエージェント・MCP・プラグイン・出力スタイル・サンドボックス）が、規則を強める向きに設定され、規則を迂回できる設定になっていないかを見る。採点するのは設定の有無ではなく、その設定でセッションの振る舞いが 1 つに決まるかどうかである。

ここで見るのは Claude Code 固有の設定だけである。危険な操作の拒否（`permissions.deny` の中身）と秘密情報の扱いは `security-ops.md` が、CLAUDE.md や規則ファイルの中身と読み込みの経路は各関心事の②③が扱う（`00-index.md` の境界）。仕様はバージョンによって変わるので、判定に迷ったら `../90-sources.md` の公式文書を開き直す。ここに書いた内容は 2026-12 の公式文書で確かめたものである。

## 段階ごとの「明確」の例

| 段 | 明確な状態 |
|---|---|
| ①明文化 | チームで共有する設定（`.claude/settings.json`・`.mcp.json`・`.claude/skills/`・`.claude/agents/`）と、各自の設定（`.claude/settings.local.json`・`CLAUDE.local.md`）の分け方が決まっている。前提とする Claude Code の最低バージョンが書いてある |
| ②参照の経路 | 共有する設定がリポジトリに入り、各自の設定は `.gitignore` に入っている。skills と サブエージェントの description が、呼ばれるべき場面を具体的に書いている |
| ③読み込み | どの指示ファイルが読み込まれるか（CLAUDE.md・AGENTS.md・`claudeMdExcludes`・`instructionFiles`）が意図どおりで、`/context all` で確かめてある。有効なプラグインと MCP サーバーが必要なものに絞られている |
| ④自動検査 | skills とサブエージェントの使えるツールが必要な範囲に限定され（`disallowed-tools`・`tools`）、`allowed-tools` の事前承認が危険な操作を含まない。MCP サーバーは許可したものだけが動く。必要に応じてサンドボックスや作業フォルダ外の読み書きの禁止を使っている |
| ⑤効果の測定 | 設定ファイル（JSON・frontmatter）の書式と、参照しているファイルの存在を CI で検査している。バージョンを上げたときに読み込みの変化を確かめる手順がある |

## 見るべきこと

### 設定の層と優先順位

設定は、管理設定 > コマンドラインの `--settings` > `.claude/settings.local.json` > `.claude/settings.json` > `~/.claude/settings.json` の順に優先される。配列の設定（`permissions.allow` など）は層をまたいで合わさる。管理設定は手元から上書きできない。リポジトリの `.claude/settings.json` の `allow` と `additionalDirectories` は、そのフォルダを信頼するまで効かない。

- `defaultMode` の `auto` と `bypassPermissions` は、プロジェクトとローカルの設定ファイルに書いても無視される（v2.1.257 以降）。リポジトリでこれに頼っている設計は成り立たない
- 管理設定の `allowManagedHooksOnly`・`allowManagedPermissionRulesOnly`・`allowManagedMcpServersOnly` があると、それぞれリポジトリ側の hooks・許可の規則・MCP サーバーが使われない。手元から見えないことがあるので、`audit.py` が見つけられなければ「不明」とし、利用者に聞く
- `disableAllHooks` はどの設定ファイルにも書ける。リポジトリの設定ファイルに入っていると、そのリポジトリの hooks がすべて止まる。`permissions.disableBypassPermissionsMode` は bypassPermissions のモードに入れなくするだけで、hooks や規則は止めない
- `pluginConfigs`（AGENTS.md を読み込むかの設定など）は、ユーザー全体の設定・`--settings`・管理設定からしか読まれない。リポジトリの `.claude/settings.json` に書いても読まれない
- 設定ファイルが JSON として読めないと、`claude -p` ではそのファイルごと無視され、hooks も deny も適用されない。⑤で設定ファイルの書式を CI で検査しているかを見るのはこのためである
- `settings.local.json` は、Claude Code が初めて書くときに git の除外設定へ自動で入る。手で作ったファイルは自動では入らないので、`.gitignore` に書く

#### 判定例
- 合格：`.claude/settings.json` に共有する `permissions` があり、`.claude/settings.local.json` は `.gitignore` に入っている。README に「個人の許可は settings.local.json に書く」とある → 4 点が目安。
- 不合格：チームで守るはずの `deny` が `.claude/settings.local.json` にだけあり、コミットされていない → 1 点前後。ほかの人の手元では適用されない。
- 境界：`defaultMode: "acceptEdits"` がリポジトリにある → 編集の確認が省かれる。小さなチームで、`deny` と CI が揃っていれば許容できる。そうでなければ各自の設定に移すよう勧める。

### 読み込む指示ファイルの選択

既定（`claude-md-or-agents-md`）では、作業フォルダとその祖先に CLAUDE.md・`.claude/CLAUDE.md`・`CLAUDE.local.md` のどれかがあると AGENTS.md は読まれない。切り替えは `/config` の Project instructions か、設定ファイルの `pluginConfigs` の `cc-plugin-agents-md@builtin` の `options.instructionFiles`（値は `claude-md-or-agents-md`・`claude-md-and-agents-md`・`claude-md`・`managed-only`）。`claudeMdExcludes` は、指定した CLAUDE.md を読み込みから外す（管理設定の CLAUDE.md は外せない）。詳しくは `../00-concepts/claude-code-loading.md`。

#### 判定例
- 合格：AGENTS.md に共通の規則、CLAUDE.md の先頭に `@AGENTS.md` と Claude Code 固有の設定があり、`/context all` で両方が読み込まれるのを確かめた → 4〜5 点。
- 不合格：CLAUDE.md と AGENTS.md の両方があり、CLAUDE.md は `@AGENTS.md` を書いておらず、`instructionFiles` の設定も無い → 1 点前後。AGENTS.md の規則が Claude Code のセッションに 1 行も届かない。
- 境界：AGENTS.md だけがあり、CLAUDE.md は無い → v2.1.277 以降なら AGENTS.md が直接読まれるので合格寄り。チームに古い CLI が残っているなら、最低バージョンを書くか CLAUDE.md に `@AGENTS.md` を置くよう勧める。

### skills とサブエージェントの使えるツールの範囲

skills の `allowed-tools` はツールを制限しない。skill が呼ばれている間、書いたツールを確認なしで使えるようにする（事前承認）。ツールを使えなくするのは `disallowed-tools` である。サブエージェントは `tools`（使えるツール）・`disallowedTools`・`permissionMode`・`isolation: worktree`（専用の作業ツリー）・`omitClaudeMd` で範囲を決める。

skills とサブエージェントの description は、呼ぶかどうかの判断に使われる。skills の description は常に文脈に入り（`disable-model-invocation: true` の skill は除く）、`when_to_use` と合わせて 1,536 文字の上限がある。曖昧だと必要な場面で呼ばれず、広すぎると関係のない場面で呼ばれる。

サブエージェントの `disallowedTools` に `Bash(terraform apply *)` のような引数つきの指定を書くと、公式文書では、その形だけでなくツール全体（この例では Bash 全体）が外れる。特定のコマンドだけを止めたいなら、`permissions.deny` か PreToolUse の hook を使う。skills の `disallowed-tools` で引数つきの指定がどう扱われるかは公式文書に書かれていないので、頼る前に実際に試す。

#### 判定例
- 合格：レビュー用のサブエージェントが `tools: Read, Grep, Glob` だけで、書き込みができない。デプロイの skill は手順の最後に `make plan` を案内し、`terraform apply` は `permissions.deny` で止めている → 4 点が目安。
- 不合格：skill の `allowed-tools` に `Bash(*)` や `Bash(git push *)` がある → 1 点前後。その skill が呼ばれている間、確認なしで任意のコマンドや push が通る。
- 境界：`allowed-tools: Bash(git add *) Bash(git commit *)` のように、取り消せる操作だけを事前承認している → 合格寄り。push や本番への操作が含まれていないかを確かめる。

### MCP サーバーとプラグイン

`.mcp.json` はリポジトリで共有する MCP サーバーの定義で、`enableAllProjectMcpServers`・`enabledMcpjsonServers`・`disabledMcpjsonServers` で有効にするものを決める。対話のセッションでは承認を求めるが、`claude -p` と SDK では確認なしに読み込まれる。プラグインは skills・サブエージェント・hooks・MCP をまとめたもので、`enabledPlugins` で有効なものはすべてのセッションで文脈を使う。`extraKnownMarketplaces` で取得元を増やせ、管理設定の `strictKnownMarketplaces` で制限できる。`npx -y pkg` のようにバージョンを付けずに起動するサーバーは、起動のたびに最新のバージョンを取得して実行する。公式の文書の例もバージョンを付けていないので、バージョンで固定するかはリポジトリで決める（`security-ops.md` の「CI と依存の取得元を固定しているか」、`audit.py` の `pitfalls.mcp_unpinned`）。

#### 判定例
- 合格：`.mcp.json` のサーバーは読み取り専用の 2 つで、資格情報は `${VAR}` で環境変数から渡し、`enabledMcpjsonServers` に名前で並べている → 4 点が目安。
- 不合格：`.mcp.json` に本番のデータベースへ書き込める接続文字列が直接書いてある → 0〜1 点。秘密情報の扱いは `security-ops` でも減点するが、ここでは「書き込めるサーバーが確認なしで `-p` から使える」ことを所見にする。
- 境界：プラグインを 10 個有効にしているが、どれが何のためかの説明が無い → 2〜3 点。使っていないものを外すと、文脈を使う量と呼び間違いが減る。

### 出力スタイルとサンドボックス

出力スタイル（`.claude/output-styles/`・`outputStyle`）は、すべての要求に付く指示であり、強制ではない。CLAUDE.md と矛盾する指示を書くと、どちらに従うかがセッションで分かれる。独自の出力スタイルは、`keep-coding-instructions: true` が無いと Claude Code に組み込まれたソフトウェア開発の指示を外してしまう。また、出力スタイルはサブエージェント（fork を除く）には効かない。

hooks のコマンドと手元で動く MCP サーバーは、サンドボックスの外で動く。

サンドボックス（`sandbox.enabled`・`sandbox.filesystem.*`・`sandbox.network.*`）は、Bash などのシェルのコマンドを OS の機能でファイルとネットワークに制限する。Read・Edit・Write のツールには適用されず、公式文書もセキュリティの境界ではないとしている。Windows では WSL2 が要る。作業フォルダの外の読み書きは、`permissions.blockReadsOutsideWorkingDirectories`・`permissions.blockWritesOutsideWorkingDirectories` でツールの側からも止められる。見張る人のいないセッションでは、管理設定かユーザー設定の `permissions.denyInsteadOfPrompting` で、確認待ちになる操作を拒否して作業を続けさせられる。

#### 判定例
- 合格：`sandbox.enabled` と `sandbox.network` の許可リストがあり、`blockReadsOutsideWorkingDirectories` も有効 → ④に加点してよい。ただし `deny` と CI の代わりにはならない。
- 不合格：出力スタイルに「テストは省略してよい」とあり、CLAUDE.md の完了の定義と矛盾する → 1 点前後。
- 境界：サンドボックスを使っていない → それだけでは減点しない。秘密情報や本番の資格情報が手元にあり、外部と通信するコマンドを実行させる運用なら、使うよう勧める。

## よくある欠陥

- AGENTS.md と CLAUDE.md の両方があり、AGENTS.md が読み込まれていない
- skill の `allowed-tools` を、ツールの制限だと思って広く書いている
- チームで守る設定が `settings.local.json` にだけある
- `.mcp.json` に書き込みのできるサーバーがあり、`-p` から確認なしで使える
- 前提とする Claude Code のバージョンが書かれておらず、バージョンによって読み込まれる文書が変わる
