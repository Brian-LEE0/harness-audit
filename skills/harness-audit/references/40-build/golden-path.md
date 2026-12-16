# build：ハーネスを新しく作る（ゴールデンパス）

ハーネスが無い、または一部しか無いリポジトリに、ハーネスを作る手順。監査と同じ評価モデル（5 段階 × 明確さの 6 属性）を、作る側から見たものである。作り終えたら `quick` で監査し、作ったものが実際に読み込まれ、実行されるかを確かめる。

テンプレートは `assets/golden-path/` にある。コピーして、`{{ }}` の部分を対象リポジトリに合わせて埋める。

**全部のテンプレートを使わない。** 最初にリポジトリの目的を判定し（`purpose-profiles.md`）、その目的で要るものだけを作る。作らないと決めたものは、理由を `harness-audit.toml` の `[purpose]` に書く。

**ハーネスと一緒に、システムの仕様を作る。** 規則が揃っていても、エラー応答の形や画面の状態の置き場所のような設計の判断が決まっていなければ、セッションごとに違う設計になる。仕様は推測で埋めず、既存のコードを測ってから利用者に聞いて決める（`system-specs.md`）。

## 作る順序

順序には理由がある。先に作ったものが、後に作るものの置き場所と書き方を決める。

| 順 | 作るもの | 段 | テンプレート | 終わったと言える状態 |
|---|---|---|---|---|
| 0a | 現状の把握 | － | － | `audit.py quick` を実行し、既にあるものと、スタックを把握した |
| 0b | 目的の判定 | － | `purpose-profiles.md` | 目的の種類・利用者・動き方・止まったときに困る人を決め、作るもの・作らないもの（理由つき）の一覧がある |
| 0c | システムの仕様 | ① | `specs/*.md.tmpl` | 目的で要るとされた仕様（全体・バックエンド・フロントエンド・データ・基盤）があり、分かれやすい判断に答えているか「未決」と書いてある |
| 1 | 完了の定義（1 つの検査コマンド） | ④ | `Taskfile.yml.tmpl` | `task verify`（または `make verify`）1 つで、いま使えるすべての検査が実行される |
| 1b | CI で完了の定義を実行する | ④ | `ci-verify.yml.tmpl` | 手元と同じ 1 つのコマンドを CI が実行し、ブランチ保護で必須のチェックになっている。CI の定義はリモートの種類（GitHub・GitLab など）に合っている |
| 2 | エントリーポイント | ③ | `AGENTS.md.tmpl`・`CLAUDE.md.tmpl` | AGENTS.md が 100 行以内の目次になっていて、CLAUDE.md が `@AGENTS.md` で読み込んでいる |
| 3 | 権限 | ④ | `settings.json.tmpl` | 取り消せない操作・本番への直接の反映・秘密情報の読み取りが `permissions.deny` にある |
| 4 | 規則の台帳 | ① | `rules.yaml.tmpl` | 規則ごとに ID・レベル・理由・センサー・直し方・例がある |
| 5 | 領域ごとの規則 | ③ | `rule-area.md.tmpl` | スタックごとに `paths:` 付きの `.claude/rules/<領域>.md` があり、80 行以内 |
| 5b | コードの書き方の規則と検査（言語ごと） | ①③④ | `rule-area.md.tmpl` | リポジトリにある言語ごとに、リンターとフォーマッターの設定、複雑さ・重複・未使用コードの検査、主なライブラリの規則があり、完了の定義のコマンドから実行される。既存の違反は baseline で固定してある（`../20-concerns/code-quality.md`） |
| 6 | ゲート | ④ | `gate-message.md` | 必須の規則にセンサーがあり、完了の定義のコマンドから実行される。失敗メッセージに直し方がある |
| 7 | 仕様・ADR・PR のテンプレート | ①② | `spec.md.tmpl`・`adr.md.tmpl`・`pull_request_template.md.tmpl` | 仕様に非機能要件の欄があり、PR に確認項目がある |
| 7g | 変更の進め方（変更の仕様・ブランチ・コミット・PR） | ①②③④ | `change-policy.md.tmpl`・`changes/*.md.tmpl`・`commitlint.config.mjs.tmpl` | 変更の仕様をいつ・どこに・どの形で書き、完了後にどう反映するかが決まり、AGENTS.md からリンクされている。ブランチの名前・マージの方法・マージ後のブランチの扱いが決まり、`main` への直接の push を止めている。コミットメッセージと PR のタイトルを CI で検査している（`../20-concerns/change-workflow.md`） |
| 8 | テストの方針 | ①④⑤ | `test-policy.md.tmpl` | テストの量・時期・性能の規則と、その検査がある |
| 9 | SLO と可用性 | ①④⑤ | `slo.md.tmpl` | API と基盤の目標が数値で書かれ、監視と負荷試験の閾値につながっている |
| 10 | お手本と生成コマンド | ② | － | 繰り返し作るもの（モジュール・API・テーブル）ごとに、お手本と生成手順（skill かコマンド）がある |
| 11 | 計測 | ⑤ | `../harness-audit.example.toml` | センサーのある必須規則の割合・例外の数・テストの実行時間を記録し、上限を超えたら失敗する |
| 12 | 監査 | － | － | `quick` で採点し、③④に 3 点未満のセルが無い |

「終わったと言える状態」は目安である。小さなリポジトリや試作の段階なら、行を省いてよい。省いた行と理由は `[purpose]` に書いておく。

### 判定例

- 終わった：`task verify` が ruff・mypy・pytest・gitleaks を順に実行し、CI の唯一のジョブもこれを呼んでいる。AGENTS.md の完了の定義にも同じコマンドが書いてある → 1 は終わり。実行するコマンドが 1 つに決まっていて、手元と CI が同じ検査をする
- 終わっていない：`Makefile` に `lint`・`test`・`check` があり、CI は `lint` と `test` だけ、AGENTS.md には「テストを実行すること」とだけある → 1 は未完。セッションはどれを実行すれば完了なのか判断できない
- 境界：`npm run verify` はあるが、E2E は時間がかかるので夜間の CI だけで実行している → 終わったと見てよい。`verify` に入れないものと、その理由（時間）と、どこで実行するかを書いてあれば十分
- 終わった：AGENTS.md が 70 行で、規則の本文は無く、各領域の `.claude/rules/*.md` へのリンクだけがある → 2 は終わり
- 終わっていない：AGENTS.md が 400 行で、規則の本文が `docs/conventions/` と二重に書いてある → 2 は未完。どちらかを正本にして、もう片方はリンクにする
- 境界：3 人のチームの試作で、規則の台帳（4）を作らず、`.claude/rules/backend.md` に規則を 8 個だけ書いている → この段階では十分なことが多い。規則が 20 個を超えたり、同じ違反が繰り返されたりしたら台帳を作る、と書いておく

## 最小構成から始める

全部を一度に作らない。規則は増やすより、確実に読み込まれ、実行されるほうが価値がある。最初の 1 日で作るのは次の 4 つでよい。

1. 完了の定義のコマンド（いま使えるリンター・型検査・テストを並べるだけ）
2. AGENTS.md と CLAUDE.md（目次と、禁止事項と、完了の定義）
3. `permissions.deny`
4. CI でそのコマンドを実行する（`ci-verify.yml.tmpl`）

この 4 つがあれば、③と④の最低限が成り立つ。規則の台帳と領域ごとの規則は、実際にセッションが間違えたところから追加していく。セッションが同じ間違いを 2 回したら、規則かセンサーを追加する時期と考えてよい。

## 作るときに守ること

### エントリーポイントは目次に徹する

AGENTS.md に規則の本文を書かない。書くのは、リポジトリの説明・どこに何があるかの表・禁止事項・完了の定義・規則の正本へのリンクだけにする。本文を書くと、正本と食い違う写しが生まれる。

### 規則には「直し方」と「例」を付ける

セッションは規則の文よりも、例と失敗メッセージから学ぶ。直し方の無い規則は、守られたかの判定はできても、違反したセッションが自分で直せない。

### hooks に頼らない

組織設定で hooks が使えない環境がある。強制は、完了の定義のコマンド・`permissions.deny`・git hooks・CI の 4 つで組み立てる。hooks を使える環境でも、hooks だけに頼った強制は、設定が変わると黙って機能しなくなる。

### 新しい CI のゲートは、いま合格するものだけを有効にする

新しく作った CI のゲートは、作った時点で合格する状態にする。合格させるには未決の項目（`OPEN`・`U-xx` など、利用者が決めていない判断）が決まっている必要があるなら、そのゲートは手動実行（`workflow_dispatch` だけ）にしておき、何が決まれば有効にできるかを書く。作った直後の最初の PR で CI が失敗すると、チームはゲートを無視するか外すことを覚えてしまう。

- 合格：`verify.yml` を追加し、手元のコピーで `task verify` が 0 で終わることを確かめてから `pull_request` で有効にした
- 不合格：データの鮮度の閾値が未決のまま `dbt source freshness` を必須のジョブに入れ、最初の PR で失敗する
- 境界：lint と型検査はいま合格するが、テストは本番相当の接続が要る → lint と型検査だけを `pull_request` で有効にし、テストは `workflow_dispatch` だけにして、有効にする条件（CI 用の接続先が決まったら）を書く

### 既にある CI・CD のワークフローは、聞かずに変えない

既にあるワークフロー（トリガー・ジョブ・デプロイの手順）は、チームの運用そのものである。build で必要だと考えても、変更するときは利用者に聞いてからにする。聞く前にできるのは、新しいワークフローを別のファイルで追加することまでにする。既存のワークフローを手動実行だけに変えたり、無効にしたりするのも変更である。

### 文書は対象リポジトリの言語で書く

テンプレートは日本語で書いてあるが、作るハーネスの文書（AGENTS.md・CLAUDE.md・規則・仕様）は、対象リポジトリの文書の言語に合わせて翻訳して書く。リポジトリに言語の規則（例：「文書は英語」）があればそれに従い、無ければ README と既存の文書の言語を見る。分からなければ利用者に聞く。

### `settings.json.tmpl` の使い方

`settings.json.tmpl` は、そのまま `.claude/settings.json` にできる、説明の無い設定の JSON にしてある（知らないキー（`$comment` など）があると、設定の検査で警告されることがあるため）。使うときは次の点に気をつける。

- `deny` は前方一致なので、空白の違い・複合コマンド（`cd x && …`）・環境変数を前に付けた形は拒否できない。クラウドの資格情報の権限で補う（`../20-concerns/security-ops.md`）
- 本番への反映は、ゲートを実行してから反映する 1 つのコマンド（例：`make deploy-prod`）だけを許す
- hooks は組織設定で無効なことがあるので、このテンプレートでは使わない
- `{{…}}` はスタックに合わせて置き換える。1 つの `{{…}}` から、そのスタックのコマンドごとに 1 行ずつ作り、要らない行は消す。`{{…}}` を 1 つでも残したまま置かない

### 数値には根拠を書く

カバレッジの下限・ファイル数の上限・タイムアウトなど、リポジトリで決めた数値には、決めた理由と参考にした資料を書く。根拠の無い数値は、後から来た人やセッションが勝手に変える。

### 生成できるものは生成する

規則の文書・API のクライアント・モジュールの文書（terraform-docs）は、正本から生成し、ずれを CI で検出する。手で同期するものは、いずれ古くなる。

## スタックごとに最初に入れるもの

| スタック | 最初に入れる検査 | 次に入れるもの |
|---|---|---|
| Terraform | `terraform fmt -check`・`validate`・tflint、`apply`・`destroy` の deny | checkov か trivy の方針の検査、`terraform test`、terraform-docs |
| バックエンド（Python） | ruff（lint と format）・mypy・pytest（タイムアウト付き） | import-linter（層の依存）・差分カバレッジ・deptry |
| バックエンド（Go） | `gofmt`・`go vet`・golangci-lint、`go test -race`（タイムアウト付き） | depguard か go-arch-lint（層の依存）・`go mod tidy` の差分の検査・govulncheck |
| JVM（Java・Kotlin） | Wrapper で版を固定した `./gradlew check` か `./mvnw verify`、Spotless（か ktlint）・Checkstyle（か detekt） | ArchUnit（層の依存）・JaCoCo の下限・SpotBugs か Error Prone |
| .NET | `dotnet format --verify-no-changes`・`TreatWarningsAsErrors`・`dotnet test`、`global.json` で SDK を固定 | NetArchTest（プロジェクト間の依存）・coverlet の下限・`Directory.Packages.props` |
| Rust | `cargo fmt --check`・`cargo clippy -- -D warnings`・`cargo test`（か nextest） | cargo-deny（ライセンス・脆弱性）・`[lints]` の共通化・`--locked` |
| バックエンド（その他） | 言語の標準のリンター・型検査・テスト | アーキテクチャテスト（ArchUnit・depguard）・差分カバレッジ |
| Kubernetes・Helm | `helm lint` か `kustomize build`、kubeconform（スキーマ）、`kubectl apply`・`delete`・`helm uninstall` の deny | kube-linter か Polaris（limits・probe）・helm-unittest・chart-testing・GitOps（Argo CD・Flux） |
| モバイル | プラットフォームの標準のリンター（`flutter analyze`・SwiftLint・Android Lint・`expo doctor`）・単体テスト、ストアへの提出の deny | Detox か Maestro の E2E・fastlane か EAS Build でビルドと配布を 1 つのコマンドに・クラッシュ率の計測 |
| フロントエンド | ESLint（typescript-eslint strict）・tsc・Vitest | 境界の検査（boundaries・dependency-cruiser）・Playwright・a11y |
| SQL・データ | sqlfluff・パイプライン定義の検証（bundle validate・dbt compile） | 層の依存の検査・データ品質のテスト・本番デプロイの deny |
| 共通 | gitleaks・リンク切れの検査・PR テンプレート | Renovate・CODEOWNERS・規則の台帳の整合検査 |

複数の言語があるリポジトリでは、言語ごとにこの表の行を選ぶ。たとえば Python の API と TypeScript の画面なら、「バックエンド（Python）」と「フロントエンド」の両方を入れ、どちらも完了の定義のコマンドから呼ぶ。1 つの言語の設定だけを入れて、ほかの言語を後回しにしない。後回しにした言語のコードは、セッションごとに書き方が変わる。

コードの品質で「次に入れるもの」には、複雑さの上限（ruff の `C901`・eslint の `complexity`・golangci-lint の `gocyclo`・Checkstyle の `CyclomaticComplexity`・clippy の `cognitive_complexity`）、重複の検査（jscpd・`dupl`・CPD）、未使用コードの検査（vulture・knip・`unused`）がある。既存のコードに違反が多いときは、上限を緩めず、baseline で既存の違反を固定してから有効にする（`../20-concerns/code-quality.md`）。

詳しい期待要素は `packs/*.toml` にある。build で作ったものは、その一覧で「見つかった」になるはずである。
