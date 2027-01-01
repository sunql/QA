"""Q4-A04 · 500 题扩容内容单测（D-10，2027-01-01 授权）。

**纯离线**：只读夹具 / 构建器 / golden.json，不连 DB、不调模型。
覆盖：

- 扩容夹具与构建器输出一致（防手改漂移）；既有 40/300/160 夹具逐字节不变；
- D-10 配额（补 200：生产 100 / 采购 36 / 历史引用 27 / 越权拒答 25 / 规则冲突 12）；
- 融合题 40 + 60 = 100（驳回 12 另账）；500 唯一题、语义键唯一、无四模式凑数；
- 新融合题全部 `candidate`（不代签）、deny 负例不带真值/证据；
- 真值可复算（从既有夹具 / golden.json 推导，不手写）。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from scripts.eval.build_fusion_cases import buildCases, buildRoster
from scripts.eval.build_fusion_expansion import (
    EXPANSION_FUSION_BY_STRATUM,
    EXPANSION_TOTAL_BY_STRATUM,
    buildExpansionCases,
    buildExpansionStems,
    buildPlans500,
    buildRoster500,
    validateExpansion,
)
from scripts.eval.fusion.contract_fixture import (
    CONTRACT_CLAUSES,
    CONTRACT_CONFLICT_CLAUSES,
)
from scripts.eval.fusion.procurement_fixture import PROCUREMENT_ROWS
from scripts.eval.fusion.schema import (
    MODES,
    buildPlanRows,
    normalizeQuestion,
    validateCases,
)
from scripts.eval.fusion.sources import sourceForRef

FIXTURE_DIR = Path(__file__).resolve().parents[3] / "scripts" / "eval" / "fixtures" / "fusion"


def _readJsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _byId(cases: list[dict[str, Any]], caseId: str) -> dict[str, Any]:
    return next(case for case in cases if case["case_id"] == caseId)


# ---------------------------------------------------------------------------
# 夹具 == 构建器（防手改漂移）；既有夹具逐字节不变
# ---------------------------------------------------------------------------


def test_expansion_fixtures_match_builder() -> None:
    assert _readJsonl(FIXTURE_DIR / "cases-expansion.jsonl") == buildExpansionCases()
    assert _readJsonl(FIXTURE_DIR / "roster-500.jsonl") == buildRoster500()
    assert _readJsonl(FIXTURE_DIR / "plans-500.jsonl") == buildPlans500()


def test_existing_fixtures_unchanged() -> None:
    """既有 40/300/160 夹具与构建器输出一致（扩容不改旧版本）。"""
    cases = buildCases()
    assert _readJsonl(FIXTURE_DIR / "cases.jsonl") == cases
    assert _readJsonl(FIXTURE_DIR / "roster.jsonl") == buildRoster(cases)
    assert _readJsonl(FIXTURE_DIR / "plans.jsonl") == buildPlanRows(cases)


def test_roster500_first300_are_historical_roster() -> None:
    """新版名册前 300 行与历史 roster.jsonl 逐行一致（历史名册只读）。"""
    historical = _readJsonl(FIXTURE_DIR / "roster.jsonl")
    roster500 = _readJsonl(FIXTURE_DIR / "roster-500.jsonl")
    assert len(historical) == 300
    assert roster500[:300] == historical


# ---------------------------------------------------------------------------
# D-10 配额与去重
# ---------------------------------------------------------------------------


def test_d10_quotas_and_validation_pass() -> None:
    result = validateExpansion()
    assert result["ok"], result["issues"]
    assert result["expansionCases"] == 60
    assert result["roster500"] == 500
    assert result["fusionTotal"] == 100
    assert result["newByStratum"] == EXPANSION_TOTAL_BY_STRATUM
    assert result["totalByStratum"] == {
        "采购": 180,
        "生产": 100,
        "规则冲突": 90,
        "历史引用": 65,
        "越权拒答": 65,
    }


def test_expansion_fusion_allocation_matches_strata() -> None:
    cases = buildExpansionCases()
    byDomain = {}
    for case in cases:
        byDomain.setdefault(case["domain"], 0)
        byDomain[case["domain"]] += 1
    assert byDomain == {
        "采购数据": 20,
        "生产数据": 20,
        "历史引用": 6,
        "权限撤权": 4,
        "数据冲突": 8,
        "数据异常": 2,
    }
    assert sum(EXPANSION_FUSION_BY_STRATUM.values()) == 60
    assert sum(EXPANSION_TOTAL_BY_STRATUM.values()) == 200


def test_roster500_has_500_unique_and_no_padding() -> None:
    roster = buildRoster500()
    ids = [row["case_id"] for row in roster]
    assert len(ids) == 500
    assert len(set(ids)) == 500, "题号必须唯一"
    semantic = {
        f"{row['domain']}::{normalizeQuestion(row['question'])}" for row in roster
    }
    assert len(semantic) == 500, "同域语义键必须唯一（不得换名复制）"

    # 融合题 100（旧 40 + 新 60）；既有 12 驳回题仍在旧 40 内（另账）
    fusionRows = [
        row for row in roster if row.get("is_fusion") or row.get("source") == "batch1-gold"
    ]
    assert len(fusionRows) == 100
    oldRows = [row for row in roster if row.get("source") == "batch1-gold"]
    statuses = {}
    for row in oldRows:
        statuses[row["review_status"]] = statuses.get(row["review_status"], 0) + 1
    assert statuses == {"approved": 28, "rejected": 12}


def test_plans500_covers_100_fusion_cases_without_padding() -> None:
    plans = buildPlans500()
    assert len(plans) == 400
    assert {row["case_id"] for row in plans} == {
        case["case_id"] for case in buildCases() + buildExpansionCases()
    }
    assert len({(row["case_id"], row["mode"]) for row in plans}) == 400
    assert {row["mode"] for row in plans} == set(MODES)
    assert all(row["status"] == "planned" for row in plans)


def test_expansion_cases_pass_schema_with_existing() -> None:
    combined = buildCases() + buildExpansionCases()
    report = validateCases(combined)
    assert report.ok, [issue.toDict() for issue in report.issues]
    assert report.validCount == 100


# ---------------------------------------------------------------------------
# 不代签 / 负例契约
# ---------------------------------------------------------------------------


def test_expansion_cases_are_candidate_not_signed() -> None:
    for case in buildExpansionCases():
        assert case["review_status"] == "candidate"
        assert case["reviewer_ref"] is None
        assert case["owner"]
        assert case["case_id"] in {f"FUSION-{n:03d}" for n in range(41, 101)}


def test_deny_cases_carry_no_truth_or_evidence() -> None:
    denies = [c for c in buildExpansionCases() if c["expected_decision"] == "deny"]
    assert len(denies) == 4
    for case in denies:
        assert case["expected_rows"] == []
        assert case["evidence_refs"] == []


def test_new_stems_are_pending_without_truth() -> None:
    stems = buildExpansionStems()
    assert len(stems) == 140
    assert stems[0]["case_id"] == "CAND-0261"
    assert stems[-1]["case_id"] == "CAND-0400"
    for stem in stems:
        assert stem["review_status"] == "pending"
        assert stem["reviewer_ref"] is None
        assert stem["is_fusion"] is False
        assert stem["source"] == "expansion-2027-01-01"
        assert "expected_rows" not in stem
        assert "evidence_refs" not in stem


def test_new_fusion_roster_rows_match_expansion_cases() -> None:
    cases = buildExpansionCases()
    roster = buildRoster500()
    newFusion = [row for row in roster if row.get("is_fusion") is True]
    assert len(newFusion) == 60
    byId = {row["case_id"]: row for row in newFusion}
    assert sorted(byId) == sorted(case["case_id"] for case in cases)
    for case in cases:
        row = byId[case["case_id"]]
        assert row["question"] == case["question"]
        assert row["review_status"] == "candidate"
        assert row["reviewer_ref"] is None
        assert row["evidence_refs"] == case["evidence_refs"]
        assert row["stratum"] in EXPANSION_TOTAL_BY_STRATUM


# ---------------------------------------------------------------------------
# 真值可复算 + 证据来源可追溯
# ---------------------------------------------------------------------------


def test_evidence_refs_all_traceable() -> None:
    for case in buildExpansionCases():
        if case["expected_decision"] == "answer":
            assert case["evidence_refs"], f"{case['case_id']} 缺证据引用"
        for ref in case["evidence_refs"]:
            assert sourceForRef(ref) is not None, f"{case['case_id']} 引用不可追溯：{ref}"
            assert sourceForRef(ref).anchorVerifiable


def test_truth_recomputable_from_fixtures() -> None:
    cases = buildExpansionCases()
    # 采购：A 组织订量合计 = D1..D7 中 org=A 的 orderedQty 求和
    expectedOrdered = sum(r.orderedQty for r in PROCUREMENT_ROWS if r.orgCode == "A")
    assert _byId(cases, "FUSION-043")["expected_rows"][0]["value"] == expectedOrdered
    # 采购：交期当天视同逾期的增量 = D2 净未交
    d2 = next(r for r in PROCUREMENT_ROWS if r.sampleId == "D2")
    assert _byId(cases, "FUSION-091")["expected_rows"][0]["value"] == d2.netOpen
    # 生产：110 / 150 = 73.33
    assert _byId(cases, "FUSION-063")["expected_rows"][0]["value"] == round(
        110 / 150 * 100, 2
    )
    # 历史引用：50 万元（golden.json p-003）
    assert _byId(cases, "FUSION-082")["expected_rows"][0]["value"] == 50
    # 规则冲突：0.5% 冲突副本 − 0.3% 原件 = 0.002
    assert _byId(cases, "FUSION-095")["expected_rows"][0]["value"] == 0.002
    # 量纲同族：0.003 比例 == 0.3%
    assert _byId(cases, "FUSION-099")["expected_rows"][0]["value"] == 1
    # 原始件与冲突副本（值来源于夹具而非手写）
    assert CONTRACT_CLAUSES[0].value == 0.003
    assert "0.5%" in CONTRACT_CONFLICT_CLAUSES[1]
