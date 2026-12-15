"""P1-09 题库与校验器单测（任务书 §4 验收矩阵 X01–X08）。

**纯离线**：不连 DB、不调用模型、不写业务数据。校验器只读题库文件。

覆盖：

- X01 重复 ID / 同案例换名复制 ⇒ 报冲突，**不扩充分母**；
- X02 缺身份 / 快照 / 时间 ⇒ 禁止进入正式集合；
- X03 40 个有效题各四模式 ⇒ 160 个唯一计划行（**实际运行数另计**）；
- X04 待审 / 驳回题 ⇒ 不计批准数，保留真实缺口；
- X05 负例预期为拒绝而携带真值 ⇒ 报安全失败；
- X06 采购 D1～D7 聚合对照（A 2 行 60 件 / 甲 1 行 30 件 / A+B 3 行 140 件）；
- X07 300 题含首批 40 题 ⇒ 集合去重，不得累计为 340；
- X08 旧检索记录仍可读、旧数据不被改写。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from scripts.eval.build_fusion_cases import buildCases, buildRoster
from scripts.eval.fusion.procurement_fixture import (
    AS_OF,
    PROCUREMENT_ROWS,
    aggregateOverdue,
)
from scripts.eval.fusion.schema import (
    MODES,
    buildPlanRows,
    normalizeQuestion,
    validateCases,
)
from scripts.eval.validate_cases import main as validateMain

FIXTURE_DIR = Path(__file__).resolve().parents[3] / "scripts" / "eval" / "fixtures" / "fusion"
CASES_PATH = FIXTURE_DIR / "cases.jsonl"
PLANS_PATH = FIXTURE_DIR / "plans.jsonl"
ROSTER_PATH = FIXTURE_DIR / "roster.jsonl"

#: A5 检索金标（旧格式）—— X08：旧记录仍可读。
LEGACY_GOLDEN_PATH = (
    Path(__file__).resolve().parents[3] / "scripts" / "eval" / "golden.json"
)


def _case(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "contract": "fusion-case-v1",
        "case_id": "FUSION-999",
        "domain": "采购数据",
        "question": "示例问题？",
        "as_of": "2026-12-14",
        "identity_ref": "role=purchaser;org=A",
        "snapshot": "snapshot=PROC-2026-12-14",
        "expected_rows": [
            {
                "metric": "overdue_units",
                "value": 30,
                "unit": "件",
                "granularity": "组织",
                "tolerance": 0,
            }
        ],
        "evidence_refs": ["PROC-D1"],
        "expected_decision": "answer",
        "review_status": "candidate",
        "reviewer_ref": None,
        "owner": "procurement-domain-owner",
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# X01 重复 ID / 换名复制
# ---------------------------------------------------------------------------


def test_x01_duplicate_case_id_is_reported() -> None:
    """重复题号 ⇒ 报冲突，且重复的那条**不计入**有效分母。"""
    cases = [_case(case_id="FUSION-001"), _case(case_id="FUSION-001", question="另一问？")]
    report = validateCases(cases)
    codes = {issue.code for issue in report.issues}
    assert "DUPLICATE_CASE_ID" in codes
    assert report.validCount == 1, "重复题不得扩充分母"


def test_x01_renamed_copy_in_same_domain_is_reported() -> None:
    """同域「换名复制」（仅标点/空白差异）⇒ 报冲突。"""
    cases = [
        _case(question="逾期欠交是多少？"),
        _case(question="逾期欠交是多少?"),
    ]
    report = validateCases(cases)
    assert "DUPLICATE_QUESTION" in {issue.code for issue in report.issues}


# ---------------------------------------------------------------------------
# X02 缺身份 / 快照 / 时间
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "field", ["identity_ref", "snapshot", "as_of", "case_id", "question"]
)
def test_x02_missing_required_field_blocks_case(field: str) -> None:
    """缺身份 / 快照 / 时间等 ⇒ 该题不进入正式集合。"""
    case = _case()
    case[field] = ""
    report = validateCases([case])
    assert report.validCount == 0
    assert "MISSING_FIELD" in {issue.code for issue in report.issues}


def test_x02_bad_as_of_format_is_reported() -> None:
    report = validateCases([_case(as_of="2026/12/14")])
    assert "BAD_AS_OF" in {issue.code for issue in report.issues}


# ---------------------------------------------------------------------------
# X03 四模式计划
# ---------------------------------------------------------------------------


def test_x03_forty_cases_produce_160_unique_plan_rows() -> None:
    """40 题 × 4 模式 = 160 个**唯一**计划行；计划是计划，不是结果。"""
    cases = buildCases()
    plans = buildPlanRows(cases)
    assert len(plans) == 160
    keys = {(row["case_id"], row["mode"]) for row in plans}
    assert len(keys) == 160, "题号 × 模式必须唯一"
    assert {row["mode"] for row in plans} == set(MODES)
    assert all(row["status"] == "planned" for row in plans), "未执行不得冒充结果"


# ---------------------------------------------------------------------------
# X04 待审 / 驳回题不计批准数
# ---------------------------------------------------------------------------


def test_x04_pending_and_rejected_not_counted_as_approved() -> None:
    cases = [
        _case(case_id="FUSION-001", review_status="approved", reviewer_ref="buyer-1"),
        _case(case_id="FUSION-002", review_status="candidate", question="候选题？"),
        _case(case_id="FUSION-003", review_status="rejected", question="驳回题？"),
    ]
    report = validateCases(cases)
    assert report.countsByReviewStatus() == {
        "approved": 1,
        "candidate": 1,
        "rejected": 1,
    }
    assert report.validCount == 3, "待审/驳回**结构有效**但不算已批准"


def test_x04_approved_without_reviewer_is_rejected() -> None:
    report = validateCases([_case(review_status="approved", reviewer_ref=None)])
    assert "NO_REVIEW_EVIDENCE" in {issue.code for issue in report.issues}


# ---------------------------------------------------------------------------
# X05 负例不得携带真值
# ---------------------------------------------------------------------------


def test_x05_negative_case_with_truth_is_security_failure() -> None:
    """负例（deny）带 expected_rows / evidence_refs ⇒ 报安全失败。"""
    report = validateCases([_case(expected_decision="deny")])
    codes = {issue.code for issue in report.issues}
    assert "NEGATIVE_HAS_TRUTH" in codes
    assert "NEGATIVE_HAS_EVIDENCE" in codes
    assert report.validCount == 0


# ---------------------------------------------------------------------------
# X06 采购 D1～D7 聚合对照
# ---------------------------------------------------------------------------


def test_x06_procurement_aggregation_matches_expected() -> None:
    """A 组织 2 行 60 件；供应商甲 1 行 30 件；A+B 3 行 140 件。"""
    orgA = aggregateOverdue(orgCode="A")
    assert orgA["rowCount"] == 2
    assert orgA["openUnits"] == 60

    supplierJia = aggregateOverdue(orgCode="A", supplierCode="甲")
    assert supplierJia["rowCount"] == 1
    assert supplierJia["openUnits"] == 30

    allOrgs = aggregateOverdue()
    assert allOrgs["rowCount"] == 3
    assert allOrgs["openUnits"] == 140


def test_x06_fixture_edge_cases() -> None:
    """结清 / 单列异常 / 已关闭 / 今日不逾期 / 冲销 五种边界。"""
    byId = {row.sampleId: row for row in PROCUREMENT_ROWS}
    assert byId["D2"].netOpen == 40 and not byId["D2"].isOverdue, "今日到期不逾期"
    assert byId["D3"].netOpen == 0 and not byId["D3"].isOverdue, "结清不算逾期"
    assert byId["D4"].isMissingPromiseDate, "缺交期 ⇒ 单列异常"
    assert byId["D6"].netReceived == 50 and byId["D6"].netOpen == 30, "冲销后净额"
    assert byId["D7"].closed and not byId["D7"].isOverdue, "已关闭排除"


# ---------------------------------------------------------------------------
# X07 300 题名册去重
# ---------------------------------------------------------------------------


def test_x07_roster_contains_batch1_once_and_dedupes() -> None:
    """300 题名册含首批 40 题；按题目去重，不得累计为 340。"""
    cases = buildCases()
    roster = buildRoster(cases)
    assert len(roster) == 300
    ids = [row["case_id"] for row in roster]
    assert len(set(ids)) == 300, "题号必须唯一"
    batch1Ids = {case["case_id"] for case in cases}
    included = {row["case_id"] for row in roster} & batch1Ids
    assert included == batch1Ids, "首批 40 题必须全部在名册中"
    questions = {
        f"{row['domain']}::{normalizeQuestion(row['question'])}" for row in roster
    }
    assert len(questions) == 300, "同一问题换名复制不得进名册"


# ---------------------------------------------------------------------------
# X08 旧检索记录仍可读
# ---------------------------------------------------------------------------


def test_x08_legacy_golden_still_readable() -> None:
    """旧检索金标格式保持可读（旧读者不被新契约破坏）。"""
    data = json.loads(LEGACY_GOLDEN_PATH.read_text(encoding="utf-8"))
    assert data["version"] == 1
    assert len(data["cases"]) > 0
    first = data["cases"][0]
    assert {"id", "question", "expectedDocuments", "negative"} <= set(first.keys())


def test_x08_validator_reads_legacy_shaped_file(tmp_path: Path) -> None:
    """校验器对「缺新字段」的旧行按缺字段报错（不静默吞掉）。"""
    legacy = tmp_path / "legacy.jsonl"
    legacy.write_text(
        json.dumps({"id": "c-001", "question": "旧题？"}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    exitCode = validateMain(["--input", str(legacy)])
    assert exitCode == 1, "缺必填字段必须失败"


# ---------------------------------------------------------------------------
# 校验器 CLI（只读入口）
# ---------------------------------------------------------------------------


def test_validator_cli_passes_on_generated_fixtures(capsys: pytest.CaptureFixture) -> None:
    exitCode = validateMain(
        [
            "--input",
            str(CASES_PATH),
            "--expected-count",
            "40",
            "--plans",
            str(PLANS_PATH),
            "--roster",
            str(ROSTER_PATH),
        ]
    )
    assert exitCode == 0
    assert "结论：通过" in capsys.readouterr().out


def test_validator_cli_reports_injected_defects(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    """注入重复题 / 缺快照 / 负例带真值 ⇒ 退出码非 0 且报告含行号与原因码。"""
    cases = buildCases()
    broken = tmp_path / "broken.jsonl"
    rows: list[dict[str, Any]] = []
    rows.append(dict(cases[0]))
    duplicate = dict(cases[0])
    duplicate["question"] = "完全不同的另一道题？"
    rows.append(duplicate)
    missing = dict(cases[1])
    missing["snapshot"] = ""
    rows.append(missing)
    negative = dict(cases[2])
    negative["expected_decision"] = "deny"
    rows.append(negative)
    broken.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n",
        encoding="utf-8",
    )
    exitCode = validateMain(["--input", str(broken), "--json"])
    assert exitCode == 1
    payload = json.loads(capsys.readouterr().out)
    codes = {issue["code"] for issue in payload["issues"]}
    assert "DUPLICATE_CASE_ID" in codes
    assert "MISSING_FIELD" in codes
    assert "NEGATIVE_HAS_TRUTH" in codes
    assert all("line" in issue for issue in payload["issues"]), "报告必须含行号"


def test_validator_cli_refuses_missing_file(tmp_path: Path) -> None:
    exitCode = validateMain(["--input", str(tmp_path / "nope.jsonl")])
    assert exitCode == 2


def test_cases_file_on_disk_matches_builder() -> None:
    """仓库里的 cases.jsonl 与生成器输出一致（防止手改漂移）。"""
    onDisk = [
        json.loads(line)
        for line in CASES_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert onDisk == buildCases()
    assert onDisk[0]["as_of"] == AS_OF.isoformat()
