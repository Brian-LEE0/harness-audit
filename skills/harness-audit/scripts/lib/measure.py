"""⑤効果の測定と非機能要件の手がかりを集める。"""
from __future__ import annotations

import re

from .fsutil import Repo, is_generated, line_no, match_any, text_of

MEASURE_GLOBS = [
    "**/*baseline*", "**/*allowlist*", "**/*allow-list*", "**/*exemption*", "**/*exclusions*",
    "**/*quarantine*", "**/quality-grades*", "**/tech-debt*", "**/*waiver*", "**/.secrets.baseline",
    "**/*_ratchet*", "**/*-ratchet*",
]
THRESHOLD_RE = re.compile(r"(fail_under|--cov-fail-under|coverageThreshold|thresholds\s*:|上限|max_[a-z_]+\s*=|ratchet)", re.I)
# 略語は大文字・単語境界で照合する（Slack・slides・eslint に一致させないため）
NFR_ACRONYM_RE = re.compile(r"\b(SL[AOI]s?|RTO|RPO)\b|\bp\(?9[059]\)?\b")
NFR_WORD_RE = re.compile(
    r"パーセンタイル|\bpercentile|レイテンシ|\blatency\b|応答時間|\bresponse time|可用性|\bavailability\b|"
    r"スループット|\bthroughput\b|タイムアウト|エラーバジェット|\berror budget|鮮度|\bfreshness\b|가용성|응답 시간",
    re.I)
LINK_ONLY_RE = re.compile(r"^\s*([-*+]|\d+\.)?\s*\[[^\]]*\]\([^)]*\)\s*([-–—:].{0,60})?$")


def _nfr_line(line: str) -> bool:
    if LINK_ONLY_RE.match(line):
        return False
    return bool(NFR_ACRONYM_RE.search(line) or NFR_WORD_RE.search(line))
MEASURABLE_RE = re.compile(r"\d+(?:\.\d+)?\s*(ms|ミリ秒|s\b|秒|分|min|時間|hours?|h\b|%|％|rps|RPS|req/s|件|MB|KB|GB)")
PERCENTILE_RE = re.compile(r"\bp\(?9[059]\)?|パーセンタイル|percentile", re.I)
AVERAGE_RE = re.compile(r"平均|average|mean", re.I)
CODE_EVIDENCE = {
    "openslo": r"apiVersion:\s*openslo/",
    "x-slo": r"x-slo|x-timeout-ms",
    "load-test-threshold": r"http_req_duration|thresholds\s*:\s*\{|p\(9[59]\)",
    "alarm-or-slo-iac": r"aws_cloudwatch_metric_alarm|aws_cloudwatch_composite_alarm|service_level_objective|google_monitoring_slo|"
                        r"google_monitoring_alert_policy|azurerm_monitor_metric_alert|kind:\s*PrometheusRule|sloth|pyrra|"
                        r"datadog_service_level_objective|grafana_slo",
    "client-timeout": r"timeout\s*=\s*\d|Timeout\(\d|timeout_seconds|setConnectTimeout|setReadTimeout|"
                      r"TimeSpan\.From(Seconds|Milliseconds)|Duration::from_(secs|millis)|context\.WithTimeout",
}


def analyze(repo: Repo, spec_files: list[str]) -> dict:
    out: dict = {}
    files = match_any(repo, MEASURE_GLOBS)
    out["measurement"] = {
        "files": files[:100],
        "threshold_settings": [],
    }
    for f in repo.files:
        if f.endswith(("pyproject.toml", "package.json", "setup.cfg", ".coveragerc", "vitest.config.ts",
                       "jest.config.js", "Makefile", ".gitlab-ci.yml")) or f.startswith(".github/workflows/"):
            text = text_of(repo, f)
            m = THRESHOLD_RE.search(text or "")
            if m:
                out["measurement"]["threshold_settings"].append(f"{f}:{line_no(text, m.start())}")

    docs = spec_files or [f for f in repo.files if f.endswith(".md")]
    mentions = []
    for f in docs:
        text = text_of(repo, f)
        if not text:
            continue
        for i, line in enumerate(text.splitlines(), 1):
            if _nfr_line(line):
                mentions.append({
                    "at": f"{f}:{i}",
                    "measurable": bool(MEASURABLE_RE.search(line)),
                    "percentile": bool(PERCENTILE_RE.search(line)),
                    "average_only": bool(AVERAGE_RE.search(line)) and not PERCENTILE_RE.search(line),
                    "text": line.strip()[:160],
                })
    code = {}
    code_files = [f for f in repo.files if f.endswith((".tf", ".yaml", ".yml", ".json", ".js", ".ts", ".py", ".go",
                                                      ".java", ".kt", ".cs", ".rs", ".rb", ".php", ".scala"))
                  and not is_generated(f)]
    for key, pat in CODE_EVIDENCE.items():
        rx = re.compile(pat)
        hits = []
        for f in code_files:
            text = text_of(repo, f)
            m = rx.search(text or "")
            if m:
                hits.append(f"{f}:{line_no(text, m.start())}")
                if len(hits) >= 10:
                    break
        code[key] = hits
    out["nfr"] = {
        "spec_files_scanned": len(docs),
        "spec_mentions": mentions[:300],
        "spec_mentions_total": len(mentions),
        "measurable_ratio": round(sum(m["measurable"] for m in mentions) / len(mentions), 2) if mentions else None,
        "code_evidence": code,
    }
    return out
