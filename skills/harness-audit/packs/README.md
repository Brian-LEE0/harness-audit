# パックの書式

パックは、スタックごとに「期待する仕組み」「仕様に書かれているべき非機能要件」「probe の質問」「task の課題」を並べた TOML ファイルである。`audit.py` が読み、見つかったかどうかを `result.json` の `stacks` に書く。新しいスタックに対応するときは、ここにファイルを 1 つ追加する。判断の補足は `references/30-stacks/` に書く。

## いまあるパック

| ファイル | 対象 | 検出の手がかり |
|---|---|---|
| `common.toml` | すべてのリポジトリ | 常に使う |
| `backend.toml` | バックエンドの共通部分と、Python・Node・Go・Ruby・PHP・Elixir のツール | ルートかワークスペースのメンバーのマニフェスト（`pyproject.toml`・`go.mod`・`pom.xml`・`*.csproj`・`Cargo.toml` など） |
| `frontend.toml` | React・Vue・Svelte・Angular | 部品のファイルが 3 つ以上 |
| `jvm.toml` | Java・Kotlin・Scala | `pom.xml`・`build.gradle*`・`settings.gradle*`・`build.sbt` |
| `dotnet.toml` | C#・F# | `*.sln`・`*.slnx`・`*.csproj`・`global.json` |
| `rust.toml` | Rust | `Cargo.toml` |
| `terraform.toml` | Terraform・OpenTofu | `*.tf` |
| `kubernetes.toml` | Helm・kustomize・helmfile・timoni | `Chart.yaml`・`kustomization.yaml` など |
| `sql-data.toml` | dbt・Databricks・Airflow・Dagster・SQLMesh・Dataform | パイプラインの定義ファイル |
| `sql-scripts.toml` | 定義ファイルの無い SQL スクリプト集 | マイグレーション・初期データ以外の `.sql` が 10 本以上 |
| `db-migrations.toml` | アプリのデータベースのマイグレーション | Flyway・Liquibase・Alembic・Rails・EF Core などのファイル |
| `mobile.toml` | Expo・React Native・Flutter・Android・iOS | `app.json`・`eas.json`・`android/`・`ios/Podfile`・`pubspec.yaml` のうち 2 つ以上 |
| `notebooks-ml.toml` | Jupyter・MLflow・DVC | ノートブックと実験管理の設定が合わせて 3 つ以上 |
| `monorepo.toml` | Turborepo・Nx・pnpm workspace・Bazel・Lerna・go.work | ルートのワークスペースの設定ファイル |

1 つのリポジトリで複数のパックが検出されるのは普通である（例：Go のサービスと Helm チャート、モノレポの各メンバー）。検出されたパックの和を見る。

## 項目

### `[pack]`

| キー | 意味 |
|---|---|
| `id` | パックの ID |
| `name` | 表示名 |
| `langs` | このパックが扱う言語・形式の ID（下の一覧）。スクリプトは、検出した言語のうち、どの検出済みパックの `langs` にも無いものを「パックの無い言語」として報告する。共通パックは `[]` |
| `detect` | このスタックがあると判定する glob |
| `detect_min` | 検出に必要な、`detect` に一致するファイルの数（既定 1）。1 つのファイルが偶然あるだけで検出しないようにするときに上げる |
| `search_in`（`[[expect]]`） | `text` を探すファイルを glob で限る。例：permissions.deny は `.claude/settings*.json` の中だけで探す（CI の YAML にある `"deny"` を数えない） |
| `detect_text` | ファイルの中身で検出する `[glob, 正規表現]` の組の一覧。例：`["Cargo.toml", '(?m)^\[workspace\]']`。一致したファイルは `detect` の件数に加える |
| `detect_ignore` | 検出のときだけ無視する glob。スクリプトは、これとは別に、次のフォルダの下を検出のときに常に無視する：`test/`・`tests/`・`testdata/`・`fixtures/`・`example/`・`examples/`・`sample/`・`samples/`・`doc/`・`docs/`・`.github/`・`third_party/`・`vendor/`・`node_modules/`・`e2e/`・`benchmark/`・`benchmarks/` |
| `always` | `true` なら検出の判定をせず常に使う（共通パック） |

`detect` は「どこに」「いくつ」あるかで書く。ファイル名だけで書くと、テスト用の `go.mod`、CI のアクションの `pyproject.toml`、アプリに同梱した `schema.sql` のような、そのスタックの本体ではないファイルでも検出してしまう。

- マニフェストは、ルートかワークスペースのメンバーにあるものだけを見る：`"{,*/,*/*/}go.mod"`（ルート・`cmd/`・`apps/api/` などの 2 階層まで）
- 1 つでは決め手にならないファイルは `detect_min` で数を求める（`*.ipynb` を 3 つ以上、など）
- 本体ではない場所は `detect_ignore` で外す（`**/migrations/**` など）

### `[[expect]]`：期待する仕組み

| キー | 意味 |
|---|---|
| `id` | 項目の ID。パックごとの短い接頭辞を付けた kebab-case（`be-`・`fe-`・`tf-`・`k8s-` など）。全パックで重複させない |
| `stage` | `define`（①）・`start`（②）・`deliver`（③）・`enforce`（④）・`measure`（⑤） |
| `concern` | 関心事（`references/20-concerns/` のファイル名） |
| `what` | 何を期待するか。別の言語・ツールで同じことをする方法があれば、括弧の中に並べる |
| `files` | どれか 1 つに一致するファイルがあれば見つかったとする glob |
| `text` | どれか 1 つが一致すれば見つかったとする正規表現（下の「パターンの書き方」） |
| `scope` | `text` を探す範囲。`config`（既定。CI・タスクランナー・設定・ゲート）、`code`（IaC やソースも含む）、`docs`（文書） |
| `langs` | 省略可。この言語のどれかを検出したときだけ判定する。どれも無ければ N/A と表示する。型検査のように、言語によっては不要なものに付ける |
| `purposes` | 省略可。リポジトリの目的がこのどれかのときだけ判定する。それ以外では N/A と表示する。目的の ID は `references/40-build/purpose-profiles.md` |

`files` と `text` の両方があるときは、どちらかが見つかれば「見つかった」とする。見つかったことは、その仕組みが実際に動いていることを意味しない。動いているかは `enforcement` の結果と、自分で確かめた内容で判断する。

`langs` と `purposes` を両方書いたときは、両方の条件を満たすときだけ判定する。どちらも書かなければ、どのリポジトリでも判定する。

### `[[nfr]]`：仕様に書かれているべき非機能要件

| キー | 意味 |
|---|---|
| `spec_keywords` | 仕様・文書の中で探す正規表現 |
| `code_patterns` | コード・IaC・設定の中で探す正規表現 |
| `purposes` | 省略可。`[[expect]]` と同じ |

### `[[probe]]` と `[[task]]`

probe の質問と task の課題の候補。対象リポジトリに合わせて具体的にし、正答を決めてから使う（`references/10-modes/probe.md`）。

## ID の一覧

言語・形式（`[pack] langs` と `[[expect]] langs`）：

`python`・`go`・`java`・`kotlin`・`csharp`・`rust`・`typescript`・`javascript`・`ruby`・`php`・`swift`・`dart`・`elixir`・`scala`。`[pack] langs` にはこれに加えて `terraform`・`sql`・`helm`・`kustomize`・`notebook` も使える。

目的（`purposes`）：

`web-service`・`api`・`frontend`・`iac`・`iac-module`・`data-pipeline`・`library`・`sdk`・`cli`・`docs`・`mobile`・`ml`・`k8s-config`・`template`。

`iac` はルートの構成（state を持ち、環境に反映する）、`iac-module` は再利用するモジュールである。backend の lock や apply の deny のように、ルートの構成にだけ要るものは `purposes = ["iac"]` にする。

## パターンの書き方

`text`・`spec_keywords`・`code_patterns` は Python の正規表現で、大文字と小文字を区別する。区別しないときは先頭に `(?i)` を付ける。

**語の境界は自動で付く。** パターンが英字か数字で始まるときは前に `(?<![\w-])` が、英字か数字で終わるときは後ろに `(?![\w-])` が付く。そのため、

- `pyright` は「Copyright」に、`pact` は「jimp-compact」に、`SLA` は「SLAs」に一致しない
- 記号で始まる・終わるパターン（`--durations`・`"strict"\s*:\s*true`・`(?m)^\s*verify\s*:`）は、その側に境界が付かない

境界を付けたくないときは、先頭に `re:` を付ける。`re:` の後ろはそのまま正規表現として使う。次の場合に使う。

- ハイフンでつながった名前の一部を探す：GitHub Actions の `golangci/golangci-lint-action` を `golangci-lint` は境界のせいで見つけられないので、`'re:golangci-lint-action'` を別に並べる。`checkov-action`・`trivy-action`・`lychee-action`・`setup-tflint` も同じ
- pre-commit のフック ID のように、前に `_` が付く名前を探す（`terraform_tflint`）。`_` は `\w` なので、`tflint` だけでは一致しない。フック ID をそのまま並べる
- 複数行にまたがる・2 つの語の組み合わせを探す：`'re:(?is)(?<![\w-])bronze(?![\w-]).{0,2000}?(?<![\w-])(silver|gold)(?![\w-])'`
- インラインのフラグ（`(?i)`・`(?m)`）は正規表現の先頭に置く必要がある。`re:` を使うときは `re:(?m)^...` のように `re:` の直後に置く

**1 語だけで決め手にならない語は、組み合わせで探す。** 層の名前（`staging` は環境名にも使う、`gold` は一般の語）、`contract`、`timeout` のような語は、単独で探すと別の意味の箇所で見つかってしまう。2 つ以上の層の名前が近くにあること、`contract:` の直後に `enforced: true` があること、のように形で絞る。

**同じことをするツールを並べる。** `what` に言語ごとの代わりを書き、`text` にもそのツールを並べる（Python の ruff と Go の golangci-lint・go vet、JVM の Spotless・Checkstyle・detekt など）。言語によって不要な項目には `langs` を付け、ほかの言語で ○ と表示されないようにする。

ロックファイル（`*.lock`・`*-lock.yaml`・`*.lock.hcl` など）と生成されたファイルは、スクリプトがすべての検索の対象から外す。ロックファイルがあるかどうかは `files` で見る。
