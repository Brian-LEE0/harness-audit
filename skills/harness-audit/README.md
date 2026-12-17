# harness-audit：フォルダの案内（人向け）

Claude Code が読むのは `SKILL.md`。このファイルは、人がスキルの中身を把握し、直すときのための案内である。

## 何をするスキルか

1. **監査**：リポジトリのハーネス（AGENTS.md・CLAUDE.md・rules・skills・権限・ゲート・CI・仕様）が、新しいセッションでも同じ品質を出せる構造かを、5 段階（①明文化 ②参照の経路 ③読み込み ④自動検査 ⑤効果の測定）× 明確さの 6 属性で採点する
2. **作成（build）**：ハーネスが無いリポジトリで、目的を判定し、それに合うハーネスとシステムの仕様をテンプレートから作る

表・数値・判定例は目安である。リポジトリの事情に合わせて判断を変えてよく、そのときは理由を書く。

## フォルダ構成

```
harness-audit/
├── SKILL.md                     Claude が最初に読む手順
├── README.md                    このファイル
├── references/
│   ├── 00-concepts/             評価の考え方（点の付け方・6 属性・5 段階・Claude Code の読み込み）
│   ├── 10-modes/                モードごとの手順（quick・spec・probe・task）
│   ├── 20-concerns/             関心事ごとの判定基準と判定例。基盤・設計・品質・運用の 4 分類 13 関心事と、重なりの境界は 00-index.md
│   ├── 30-stacks/               スタックごとの判断のメモ（Terraform・バックエンド・フロントエンド・SQL）
│   ├── 40-build/                作り方（目的の判定・ゴールデンパス・システムの仕様）
│   └── 90-sources.md            出典
├── packs/*.toml                 スタックごとに期待する仕組みの一覧（スクリプトが検索する正本）
├── assets/
│   ├── golden-path/             作るときのテンプレート（AGENTS.md・Taskfile・rules・仕様・変更の進め方・SLO・テスト方針 など）
│   │   └── specs/               システムの仕様のテンプレート（全体・バックエンド・フロントエンド・データ・基盤）
│   ├── lexicon/                 曖昧な言葉の一覧（日本語・英語・韓国語）
│   ├── report-template.md       報告の形
│   └── harness-audit.example.toml  対象リポジトリに置く設定の例
└── scripts/
    ├── audit.py                 quick の静的な検査（対象を書き換えない）
    ├── probe_run.py             新しいセッションに質問して答えを集める（claude -p を使う。費用がかかる）
    ├── task_run.py              対象のコピーで課題を解かせ、ゲートの結果を集める（費用がかかる）
    ├── update_check.py          公開リポジトリに新しいバージョンがあるかを確かめる（--apply で置き換える）
    └── lib/                     上の 3 つが使う部品
evals/                           スキルの動作確認の依頼と期待する結果（fixtures/ に小さな対象リポジトリ）
tests/                           scripts/ の回帰テスト（標準ライブラリだけ。claude は呼ばない）
```

スクリプトを変えたら、スキルのフォルダで `python -m unittest discover -s tests` を実行する。

バージョンは `VERSION`、利用者に見える変更は `CHANGELOG.md` に書く。公開する変更を入れたら、両方を同じ変更で更新する。

バージョンの付け方は次のとおり。

- 公開した日の日付を `YYYY.MM.DD` で書く（例 `2026.12.15`）。日付は公開する人の手元の日付にする
- 同じ日に 2 回目以降を公開するときは、末尾に `.N` を付ける。2 回目が `.1`、3 回目が `.2`（例 `2026.12.15.1`）
- 取り下げたバージョンの番号（`update_check.py` の `WITHDRAWN`）は使い直さない。その日の最初の公開でも `.1` から始める
- 未来の日付を使わない。前のバージョンより大きくするために日付を進めない。同じ日なら `.N` を増やす
- バージョンは数字の組として比べる。`2026.12.15` < `2026.12.15.1` < `2026.12.15.2` < `2026.12.16`
- 公開する前に `python scripts/update_check.py --lint` を実行する。書式・未来の日付・`CHANGELOG.md` の先頭の見出しとの一致を確かめる

`update_check.py` はこの `VERSION` を公開リポジトリと比べる。開発用の手元のコピーには `.harness-audit-dev` を置くと、バージョンの確認を実行しない（公開リポジトリには入れない）。

## よく直す場所

| 直したいこと | 直すファイル |
|---|---|
| スタックの検出や、期待する仕組みを増やす | `packs/*.toml`（書き方は `packs/README.md`） |
| 判定の基準や判定例を変える | `references/20-concerns/` の該当ファイル |
| 目的ごとに作るものを変える | `references/40-build/purpose-profiles.md` |
| テンプレートを変える | `assets/golden-path/` |
| 既定の予算（行数など） | `scripts/lib/config.py` の `DEFAULTS`。対象ごとに変えるなら、対象の `harness-audit.toml` |

## 実行例

```powershell
python "$HOME\.claude\skills\harness-audit\scripts\audit.py" quick "C:\path\to\repo" --out "$env:TEMP\ha-out"
```

```powershell
python "$HOME\.claude\skills\harness-audit\scripts\probe_run.py" "C:\path\to\repo" --probes "$env:TEMP\probes.toml" --out "$env:TEMP\ha-probe" --ablate --dry-run
```

`--dry-run` で回数と費用の上限を確かめてから、外して実行する。
