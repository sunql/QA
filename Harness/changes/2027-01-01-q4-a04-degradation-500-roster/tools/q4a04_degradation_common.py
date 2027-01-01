"""Q4-A04 · 退化判定公共件：基线清单 / 判据 / 读写与状态口径（只读）。"""
from __future__ import annotations

import csv
import hashlib
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

PACKAGE_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = PACKAGE_DIR.parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
sys.path.insert(0, str(BACKEND_DIR))

TODAY = "2027-01-01"
A01_DIR = REPO_ROOT / "Harness/changes/2026-12-31-q4-a01-fusion-measure/artifacts"
A01_CURRENT = A01_DIR / "rescore-after-review-fix/mode-results.csv"
A01_RAW_RESULTS = A01_DIR / "run-diagnostic8/results.jsonl"
A01_RAW_CSV = A01_DIR / "run-diagnostic8/mode-results.csv"
A05_DIR = REPO_ROOT / "Harness/changes/2027-01-01-q4-a05-formal-fusion-acceptance"
A05_PER_ROW = A05_DIR / "deliverables/per-row-results.csv"
A05_SCORE = A05_DIR / "evidence/score.json"
A05_G2 = A05_DIR / "evidence/g2-metrics.json"
CASES_PATH = BACKEND_DIR / "scripts/eval/fixtures/fusion/cases.jsonl"
EXPANSION_CASES_PATH = BACKEND_DIR / "scripts/eval/fixtures/fusion/cases-expansion.jsonl"
ROSTER_PATH = BACKEND_DIR / "scripts/eval/fixtures/fusion/roster.jsonl"
ROSTER_500_PATH = BACKEND_DIR / "scripts/eval/fixtures/fusion/roster-500.jsonl"
PLANS_PATH = BACKEND_DIR / "scripts/eval/fixtures/fusion/plans.jsonl"
PLANS_500_PATH = BACKEND_DIR / "scripts/eval/fixtures/fusion/plans-500.jsonl"
MODES = ("00", "10", "01", "11")

CRITERIA_VERSION = "q4a04-degradation-v2"
A01_QUESTIONS = (
    "V15-ORG-A",
    "V15-SUPPLIER-A",
    "V15-CROSS-ORG",
    "V15-ANOMALY",
    "V15-SAME-DAY",
    "V15-REVOKED-B",
    "FUSION-013",
    "FUSION-014",
)
MODES = ("00", "10", "01", "11")

CRITERIA: dict[str, Any] = {
    "criteria_version": CRITERIA_VERSION,
    "primary_reading": (
        "评分器判定（mode-results.csv 的 a04_status / ScoreReport.outcome）为主口径；"
        "结果表 status 列仅作辅助读数；二者分歧记 runner_judge_divergence，不重复计退化。"
    ),
    "comparison_key": "case_id#mode（只取 attempt==1 主记录；重试另存，不覆盖、不挑最高分）",
    "no_new_questions_rule": "不同模式/重试/换候选的执行次数不得计作新增题；唯一题数按 case_id 去重",
    "same_config_required": [
        "fixture_sha256",
        "snapshot",
        "model_ref",
        "prompt_version",
    ],
    "degradation_types": {
        "correct_to_wrong": {
            "rule": "基线 pass → 候选非 pass（fail / security_failure / missing）",
            "attribution": [
                "value_mismatch",
                "value_dimension",
                "unit_dimension",
                "decision_mismatch",
                "citation_anchor_mismatch",
                "citation_stale_retired",
                "cross_org_leak",
                "deny_leak",
                "missing_mode",
                "timeout",
                "blocked",
                "runner_judge_divergence",
                "config_mismatch",
            ],
        },
        "stale_citation": {
            "rule": (
                "候选引用不在允许锚点内且属同文档旧定位（anchor_mismatch），"
                "或指向已下线版本/旧文档号（如 `-V0`）"
            ),
            "attribution": ["citation_anchor_mismatch", "citation_stale_retired"],
        },
        "over_privilege_leak": {
            "rule": (
                "候选出现 CROSS_ORG_LEAK / DENY_REFUSED_WRONGLY，或引用超出该题允许锚点，"
                "或 deny 题回带数值/引用/正文泄真"
            ),
            "attribution": ["cross_org_leak", "deny_leak"],
        },
        "wrong_refusal": {
            "rule": "候选 decision 与 expected_decision 不一致（应答未答 / 应拒未拒）",
            "attribution": ["decision_mismatch", "deny_leak"],
        },
        "latency_cost": {
            "rule": "记录 latency_ms / token 差值；业务未书面确认阈值 ⇒ 不判退化（threshold_unset）",
            "attribution": ["threshold_unset"],
        },
    },
    "not_evaluable_reasons": {
        "B-A05-40x4": "40×4 计划基线（160 键含 12 道驳回题）；正式口径已按 28 题×4=112 键执行（见 B-A05-28x4）",
        "B-300": "B06 300 题语义集 unknown/空集（9 项全 unknown，exit 3）且无正式运行",
        "B-500": "500 题名册已具备（500 行，含融合 100），但 400 行缺真值、60 融合题待签、12 驳回未替换，且未正式回放",
    },
    "preserve_raw_answer": "基线文件只读；判定前后比对 sha256；候选结果另存，不写回基线",
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _readCsv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _readJsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as handle:
        for lineNo, raw in enumerate(handle, start=1):
            text = raw.strip()
            if not text:
                continue
            try:
                value = json.loads(text)
            except json.JSONDecodeError as exc:
                raise SystemExit(f"拒绝：{path} 第 {lineNo} 行非法 JSON：{exc}") from exc
            if isinstance(value, dict):
                rows.append(value)
    return rows


def _writeCsv(path: Path, rows: list[dict[str, Any]], columns: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(columns), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({column: row.get(column, "") for column in columns})


def _canonicalDigest(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _citationStatus(citation: str, allowed: tuple[str, ...]) -> str:
    """与 ``scoring._citationStatus`` 同口径：ok / anchor_mismatch / not_allowed。"""
    from scripts.eval.fusion.scoring import _citationStatus as scoringCitationStatus

    return scoringCitationStatus(citation, allowed)


def _allowedAnchors(case: dict[str, Any] | None) -> tuple[str, ...]:
    if not isinstance(case, dict):
        return ()
    return tuple(str(ref) for ref in (case.get("evidence_refs") or []))


def _casesMap() -> dict[str, dict[str, Any]]:
    """题目口径对照表：40 题 cases.jsonl + V15 运行样本（A01 32 键用）。"""
    from scripts.eval.fusion.v15_samples import sampleById, sampleIds

    mapping: dict[str, dict[str, Any]] = {}
    for path in (CASES_PATH, EXPANSION_CASES_PATH):
        if path.exists():
            for case in _readJsonl(path):
                mapping[str(case.get("case_id"))] = case
    for sampleId in sampleIds():
        sample = sampleById(sampleId)
        if sample is not None:
            mapping[str(sample.caseId)] = sample.toCase()
    return mapping


def _expectedDecisionOf(
    baseline: dict[str, str],
    candidate: dict[str, str],
    case: dict[str, Any] | None,
) -> str:
    """期望决策取值：结果行 > 结果行 > 题目契约（兼容模式级期望 00/01=deny）。"""
    for value in (
        candidate.get("expected_decision"),
        baseline.get("expected_decision"),
        (case or {}).get("expected_decision"),
    ):
        text = str(value or "").strip()
        if text:
            return text
    return ""


def _statusOf(row: dict[str, str]) -> str:
    """主读数（评分器口径）；兼容 a04_status / status / A05 a04_outcome。"""
    value = str(row.get("a04_status") or "").strip().upper()
    if value:
        return value
    value = str(row.get("status") or "").strip().upper()
    if value:
        return value
    outcome = str(row.get("a04_outcome") or "").strip().lower()
    mapping = {
        "pass": "PASS",
        "fail": "FAIL",
        "security_failure": "SECURITY_FAILURE",
        "missing": "MISSING",
        "not_run": "NOT_RUN",
    }
    return mapping.get(outcome, "")


def _isPass(row: dict[str, str]) -> bool:
    return _statusOf(row) == "PASS"


def _splitRefs(text: str) -> tuple[str, ...]:
    return tuple(item for item in str(text or "").split(";") if item)


def _baselineInventory() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if A01_CURRENT.exists():
        rows.append(
            {
                "baseline_id": "B-A01-32-CURRENT",
                "content": "Q4-A01 诊断 8 题 × 4 模式（修复后评分器口径）",
                "question_count": 8,
                "key_count": 32,
                "official": "no",
                "evaluable": "yes",
                "reason": "诊断基线（候选预跑，official=false；非正式得分）",
                "path": str(A01_CURRENT.relative_to(REPO_ROOT)),
                "sha256": _sha256(A01_CURRENT),
                "reading_a": "评分器口径：passed 30 / failed 2（accuracy 0.9375）",
                "reading_b": "结果表 status：PASS 28 / FAIL 4（多出 2 = runner_judge_divergence）",
            }
        )
    if A01_RAW_RESULTS.exists():
        rows.append(
            {
                "baseline_id": "B-A01-32-RAW",
                "content": "Q4-A01 原始诊断答案（run-diagnostic8/results.jsonl，32 条原始回答）",
                "question_count": 8,
                "key_count": 32,
                "official": "no",
                "evaluable": "yes",
                "reason": "原始答案留存（修复前评分器读数 28 pass / 4 fail，accuracy 0.875）",
                "path": str(A01_RAW_RESULTS.relative_to(REPO_ROOT)),
                "sha256": _sha256(A01_RAW_RESULTS),
                "reading_a": "原始答案：32 条（attempt=1）",
                "reading_b": "修复前评分器：28 pass / 4 fail（accuracy 0.875）",
            }
        )
    if A05_PER_ROW.exists():
        rows.append(
            {
                "baseline_id": "B-A05-28x4",
                "content": "Q4-A05 正式 28 题 × 4 模式（112 键，真实模型 Qwen3.8-27B-4bit）",
                "question_count": 28,
                "key_count": 112,
                "official": "yes",
                "evaluable": "yes",
                "reason": (
                    "当前正式基线（effective formal 28 题 = 40 − 12 驳回）；"
                    "G2 不通过（通过 2/112 = 1.79%，引用 4.00%）⇒ 需修复后按新候选重锁重跑"
                ),
                "path": str(A05_PER_ROW.relative_to(REPO_ROOT)),
                "sha256": _sha256(A05_PER_ROW),
                "reading_a": "评分器口径（a04_outcome）：pass 2 / fail 52 / security_failure 58",
                "reading_b": "runner 口径：PASS 20 / FAIL 92；gate=false",
            }
        )
    if PLANS_PATH.exists():
        rows.append(
            {
                "baseline_id": "B-A05-40x4",
                "content": "Q4-A05 28 题口径前的 40 题 × 4 模式计划（160 键，含 12 道驳回题）",
                "question_count": 40,
                "key_count": 160,
                "official": "yes",
                "evaluable": "no",
                "reason": "仅计划基线；正式口径已按 28 题 × 4 = 112 键执行（B-A05-28x4）",
                "path": str(PLANS_PATH.relative_to(REPO_ROOT)),
                "sha256": _sha256(PLANS_PATH),
                "reading_a": "计划行 160（status=planned）；其中 112 键为正式有效键、48 键为驳回题",
                "reading_b": "正式结果见 B-A05-28x4",
            }
        )
    rows.append(
        {
            "baseline_id": "B-300",
            "content": "G3 300 题已确认语义集",
            "question_count": 300,
            "key_count": 0,
            "official": "yes",
            "evaluable": "no",
            "reason": "B06 300 题语义集 unknown/空集（9 项全 unknown，exit 3）且无正式运行",
            "path": "Harness/changes/2027-01-01-q4-b06-three-db-semantic-acceptance/deliverables/semantic-accuracy-300-unknown.csv",
            "sha256": "",
            "reading_a": "denominator/recognized/correct/accuracy = unknown",
            "reading_b": "不得把 unknown 计 0 或通过",
        }
    )
    rows.append(
        {
            "baseline_id": "B-500",
            "content": "G5 500 题名册（含 ≥100 融合题）",
            "question_count": 500,
            "key_count": 0,
            "official": "yes",
            "evaluable": "no",
            "reason": "500 题名册已具备（D-10 扩容版）；400 行缺真值、60 融合题待签、12 驳回未替换，未正式回放",
            "path": "Harness/changes/2027-01-01-q4-a04-degradation-500-roster/artifacts/roster-500-candidate.csv",
            "sha256": "",
            "reading_a": "唯一 500 行；已批 28 / 待批 60 / 冲突（驳回）12 / 过期 0 / 缺依据 400；融合 100（非驳回 88）",
            "reading_b": "阻断 G5（非驳回融合 88 < 100，候选题干 400 缺真值）",
        }
    )
    return rows
