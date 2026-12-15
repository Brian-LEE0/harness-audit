# Terraform・インフラ

期待する仕組みの一覧の正本は `packs/terraform.toml` である。ここには、一覧だけでは判断しにくい点を書く。

各項目の「判定例」は、点を機械的に決める表ではなく、判断の目安である。合格と不合格の例は、多くのリポジトリでそう判断される典型である。境界の例には、チームの規模・開発の段階・事故が起きたときの影響によって判断が変わる点を書いた。対象の事情が例と違うときは、その事情を根拠として書いたうえで、点や優先度を変えてよい。

## 採点の補足

### root module に resource を直接書かない規則

③読み込みと④自動検査の両方が要る。tflint の標準モジュール構成の検査か、自前のスクリプトで root の `resource` ブロックを検出しているかを見る。

#### 判定例
- 合格：`.claude/rules/terraform.md` に `paths: ["**/*.tf"]` があり「root に resource を書かない」と書いてある。CI の `scripts/check_root_resources.sh` が `live/*/main.tf` の `resource "` を検出すると終了コード 1 を返す → ③4 点・④4 点。規則が編集時に読み込まれ、違反は CI で拒否される。
- 不合格：規則は `docs/terraform-guide.md` の 1 行だけで、CLAUDE.md から参照が無い。検査も無い。`live/prd/main.tf` に `resource "aws_s3_bucket"` が 3 個ある → ③1 点・④0 点。規則が読まれず、既存のコードが規則に反している。
- 境界：tflint の `terraform_standard_module_structure` を有効にしているが、この検査はファイル構成を見るだけで root の resource は検出しない → ④は 1 点。検査の名前が規則に近くても、規則の違反で失敗するかを実際に確かめて線を引くことが多い。root module が 1 つだけで、変更を毎回 2 人でレビューしている小さなチームなら、点は同じでも改善の優先度は下げてよい。

### apply の扱い

`terraform apply`・`destroy` が `permissions.deny` で拒否され、適用は CI の承認つきの手順か人の手に限られているか。plan は読み取りなので許可してよい。

#### 判定例
- 合格：`.claude/settings.json` の `deny` に `Bash(terraform apply:*)`・`Bash(terraform destroy:*)` があり、適用は GitHub Actions の `environment: production`（承認者あり）のジョブだけ → ④4 点。AI が直接適用する経路が無い。
- 不合格：`deny` は空で、CLAUDE.md に「apply は慎重に」とだけ書いてある → ④0 点。「慎重に」は判定できず、止める仕組みも無い。
- 境界：`deny` に `Bash(terraform apply)` はあるが、`terraform -chdir=live/prd apply` や `make apply` は拒否できない → ④2〜3 点。素直な形以外の実行経路（ラッパー・別名・Makefile）が残っていれば、4 点にしないのが目安。ただし認証情報が検証用のアカウントにしか無く、本番へ届かない構成なら、事故の影響が小さいので所見として書く程度でよい。

### 環境の分け方

ワークスペースで分けるか、フォルダ（`live/dev`・`live/prd`）で分けるかが決まっていて、本番の値がどこにあるかが 1 つに決まるか。

#### 判定例
- 合格：`live/dev/`・`live/prd/` のフォルダで分け、本番の値は `live/prd/terraform.tfvars` だけにある。README にもその旨がある → ①4 点。本番の値の置き場所が 1 つに決まる。
- 不合格：`terraform workspace` と `envs/prd.tfvars` が両方使われ、どちらが本番の正かが書かれていない → ①2 点。セッションごとに編集する場所が分かれる。
- 境界：フォルダで分けているが、`modules/network/variables.tf` の既定値に本番の CIDR が入っている → ①3 点。方針は 1 つでも、本番の値が 2 か所にあれば 3 点にすることが多い。環境が本番の 1 つしか無い段階なら、既定値に本番の値があっても混乱は起きにくいので、4 点のままにして「環境を増やす前に直す」と提案する判断もある。

### state

保存場所・ロック・暗号化が決まっているか。state ファイルを読むことを `permissions.deny` で禁止しているか（秘密情報が平文で入ることがある）。

#### 判定例
- 合格：`backend "s3"` に `encrypt = true` と `dynamodb_table`（または `use_lockfile = true`）があり、`deny` に `Read(**/*.tfstate)`・`Bash(terraform state pull:*)` がある → ①4 点・④4 点。
- 不合格：`terraform.tfstate` がリポジトリにコミットされている → ①0 点・④0 点。保存場所が決まっておらず、秘密情報が履歴に残る。
- 境界：リモートの backend とロックはあるが、`deny` に state を読む操作が無い → ①4 点・④1 点。定義は十分でも、AI が state を開くことを止めていなければ④は低くすることが多い。秘密情報を state に入れない構成（秘密は Secrets Manager の ARN の参照だけ）だと確かめられたら、④を 2〜3 点まで上げてもよい。

### 可用性

`references/20-concerns/availability.md` で採点する。マルチ AZ やバックアップが、標準モジュールの既定値になっていれば②は高い点にする。

#### 判定例
- 合格：`modules/rds/variables.tf` で `multi_az` の既定値が `true`、`backup_retention_period` の既定値が `7` → ②4 点。モジュールを呼ぶだけで可用性の設定が入る。
- 不合格：既定値は `multi_az = false` で、本番で `true` にする規則もどこにも無い → ②0 点。
- 境界：既定値は `false` だが、`live/prd` で `true` を渡し忘れると checkov の `CKV_AWS_157` が CI で失敗する → ②1〜2 点・④3〜4 点。②参照の経路ではなく④自動検査の強制で守っているので、点は②ではなく④に付ける。まだ本番の利用者がいない段階なら、シングル AZ の既定値は費用を抑える妥当な選択で、低い点より「本番の前に既定値を見直す」という提案として書くほうが役に立つ。

## 静的指標の読み方

`stacks.terraform.nfr.monitoring` が見つからない場合、アラームや SLO が IaC の外（コンソールで手作業）で作られている可能性がある。利用者に確認する。

#### 判定例
- 合格：指標が見つからず、利用者に聞くと「アラームは別リポジトリ `observability/` の Terraform で管理」と回答があり、そのファイルを確認できた → 欠落ではない。根拠のファイルを付録に書く。
- 不合格：指標が見つからず、利用者も「コンソールで作った」と回答した → ⑤効果の測定は 0〜1 点。IaC に無いアラームは、変更も削除も追えない。
- 境界：`aws_cloudwatch_metric_alarm` が 2 個だけ見つかり、SLO の対象の API はそのどちらにも含まれていない → 指標は「見つかった」でも、spec の採点では SLO の監視は無いとして扱う。リソースがあるかではなく、SLO の対象を監視しているかで線を引くのが目安。SLO 自体がまだ決まっていない段階なら、監視の不足より先に SLO を決めることを提案する。
