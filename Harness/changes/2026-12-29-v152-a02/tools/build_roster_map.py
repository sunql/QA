#!/usr/bin/env python3
"""A02 · 冻结名册与争议/占位状态表的**生成器**（离线；只读；不代签）。

## 生成什么

| 产物 | 内容 | 口径来源 |
|---|---|---|
| ``roster-map.csv`` | 40 题 × (角色 / 事实来源 / 规则 / 版本 / 负面样例 / 锚点 / 签核状态 / 争议) | ``pending-signatures.csv`` + ``roster-diff.csv`` + ``anchors.csv`` + ``cases.jsonl`` + ``disputes.csv`` |
| ``disputes-status.csv`` | Q1～Q12 逐条状态（已确认 / BLOCKED / 待业务确认 + 责任人 + 影响题数） | ``disputes.csv`` |
| ``placeholders-status.csv`` | 11 个占位题逐条状态（真值 / 条款 / 锚点 待谁给） | ``pending-signatures.csv.truth_placeholder=yes`` + ``cases.jsonl`` + ``anchors.csv`` |

## 纪律

- **只读**：不写回 ``review_status`` / ``reviewer_ref``、不裁定争议、不改 R17 证据；
- **不臆造**：每一列都能指回原始文件；缺失就写空，**不补**；
- 争议「状态」只有三种取值，且**没有任何一题被代签**：
  - ``待业务确认``（原台账未裁定）；
  - ``已确认``（仅当原台账 ``status`` 已非「未裁定」）；
  - ``BLOCKED``（原台账未裁定 **且** 该争议的待办无法在技术侧闭环）。

## 用法

```bash
cd backend && .venv/bin/python ../Harness/changes/2026-12-29-v152-a02/tools/build_roster_map.py
```

⚠️ 本生成器**不连数据库、不调模型**，纯离线复算。
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[4]
_R17 = _ROOT / "Harness" / "changes" / "2026-12-27-v152-r17"
_OUT = Path(__file__).resolve().parents[1]
_CASES = _ROOT / "backend" / "scripts" / "eval" / "fixtures" / "fusion" / "cases.jsonl"

#: 争议未裁定 ⇒ 待业务确认；若该争议同时被「锚点不可核 / 真值占位」锁死 ⇒ BLOCKED。
_STATUS_PENDING = "待业务确认"
_STATUS_CONFIRMED = "已确认"
_STATUS_BLOCKED = "BLOCKED"


def _readCsv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _readCases() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    with _CASES.open(encoding="utf-8") as handle:
        for raw in handle:
            text = raw.strip()
            if text:
                cases.append(json.loads(text))
    return cases


def _writeCsv(name: str, rows: list[dict[str, Any]], headers: list[str]) -> Path:
    target = _OUT / name
    with target.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in headers})
    print(f"写出：{target}（{len(rows)} 行）")
    return target


# =============================================================================
# 名册映射
# =============================================================================

_ROSTER_COLUMNS = [
    "case_id",
    "domain",
    "signer_role",
    "evidence_refs",
    "citation_locator",
    "anchor",
    "anchor_status",
    "applicable_rules",
    "approved_rule_code",
    "snapshot",
    "as_of",
    "question_version",
    "identity_ref",
    "is_negative_example",
    "expected_decision",
    "expected_truth",
    "truth_placeholder",
    "answerability",
    "review_status",
    "reviewer_ref",
    "dispute_codes",
    "dispute_owner",
    "binding_status",
    "gap_codes",
    "required_to_close",
    "pre_run_ran",
]


def _buildRosterMap() -> list[dict[str, Any]]:
    pending = {row["case_id"]: row for row in _readCsv(_R17 / "pending-signatures.csv")}
    rosterDiff = {row["case_id"]: row for row in _readCsv(_R17 / "roster-diff.csv")}
    anchors = {row["case_id"]: row for row in _readCsv(_R17 / "anchors.csv")}
    disputes = {row["dispute_code"]: row for row in _readCsv(_R17 / "disputes.csv")}
    cases = {case["case_id"]: case for case in _readCases()}

    #: R17 32 次预跑里真正跑过的题（只有 FUSION-013 / 014 来自正式 40 题）。
    preRun = {"FUSION-013", "FUSION-014"}

    rows: list[dict[str, Any]] = []
    for caseId in sorted(cases):
        case = cases[caseId]
        sign = pending.get(caseId, {})
        diff = rosterDiff.get(caseId, {})
        anchor = anchors.get(caseId, {})
        disputeCodes = [
            code for code in (sign.get("dispute_codes") or "").split(";") if code
        ]
        approvedRuleCodes = [
            disputes[code]["approved_rule_code"]
            for code in disputeCodes
            if code in disputes and disputes[code]["approved_rule_code"]
        ]
        expectedRows = case.get("expected_rows") or []
        rows.append(
            {
                "case_id": caseId,
                "domain": case.get("domain", ""),
                "signer_role": sign.get("signer_role", ""),
                "evidence_refs": ";".join(
                    str(ref) for ref in (case.get("evidence_refs") or [])
                ),
                "citation_locator": diff.get("citation_locator", ""),
                "anchor": anchor.get("anchor", ""),
                "anchor_status": anchor.get("anchor_status", "未登记"),
                "applicable_rules": diff.get("applicable_rules", ""),
                "approved_rule_code": ";".join(approvedRuleCodes),
                "snapshot": case.get("snapshot", ""),
                "as_of": case.get("as_of", ""),
                "question_version": diff.get("question_version", ""),
                "identity_ref": case.get("identity_ref", ""),
                "is_negative_example": (
                    "是" if case.get("expected_decision") == "deny" else "否"
                ),
                "expected_decision": case.get("expected_decision", ""),
                "expected_truth": ";".join(
                    f"{row.get('metric')}={row.get('value')} "
                    f"{row.get('unit', '')}@{row.get('granularity', '')}".strip()
                    for row in expectedRows
                    if isinstance(row, dict)
                ),
                "truth_placeholder": sign.get("truth_placeholder", ""),
                "answerability": sign.get("answerability", ""),
                "review_status": case.get("review_status", ""),
                "reviewer_ref": case.get("reviewer_ref") or "",
                "dispute_codes": ";".join(disputeCodes),
                "dispute_owner": diff.get("dispute_owner", ""),
                "binding_status": diff.get("binding_status", ""),
                "gap_codes": diff.get("gap_codes", ""),
                "required_to_close": diff.get("required_to_close", ""),
                "pre_run_ran": "是" if caseId in preRun else "否",
            }
        )
    return rows


# =============================================================================
# 争议状态
# =============================================================================

_DISPUTE_COLUMNS = [
    "dispute_code",
    "title",
    "business_owner",
    "status_in_ledger",
    "a02_status",
    "affected_case_count",
    "blocked_case_count",
    "affected_cases",
    "options",
    "required_to_close",
    "retest_condition",
    "ruling",
    "conclusion",
    "approved_rule_code",
    "approved_by",
    "confirm_dimensions",
    "blocking_basis",
]

#: 每条争议需要业务核定的维度（任务书 §2：分母 / 单位 / 时间 / 数据域 / 真实资料锚点）。
_CONFIRM_DIMENSIONS: dict[str, str] = {
    "Q1": "单位 · 金额口径 · 数据域（夹具 D1～D7 无金额）",
    "Q2": "时间（今日到期是否算逾期）",
    "Q3": "分母（逾期三条件 / 净未交量）",
    "Q4": "数据域（已关闭订单行是否排除）",
    "Q5": "数据域（缺承诺交期归类）",
    "Q6": "数据域 · 权限（跨组织可见性 / 全局汇总）",
    "Q7": "数据域（供应商维度是否跨组织合并）",
    "Q8": "数据域 · 权限（SELF 行谓词）",
    "Q9": "真实资料锚点 · 真值（合同条款 / 占位题）",
    "Q10": "数据域（数据冲突时以哪一侧为准）",
    "Q11": "权限 · 行为口径（撤权后）",
    "Q12": "时间 · 数据域（追问继承 / 脏数据阈值）",
}


def _buildDisputesStatus() -> list[dict[str, Any]]:
    pending = {row["case_id"]: row for row in _readCsv(_R17 / "pending-signatures.csv")}
    anchors = {row["case_id"]: row for row in _readCsv(_R17 / "anchors.csv")}
    placeholderCases = {
        caseId
        for caseId, row in pending.items()
        if (row.get("truth_placeholder") or "").strip().lower() == "yes"
    }
    blockedAnchorCases = {
        caseId
        for caseId, row in anchors.items()
        if (row.get("anchor_status") or "").strip() == "blocked_anchor_unverifiable"
    }
    rows: list[dict[str, Any]] = []
    for row in _readCsv(_R17 / "disputes.csv"):
        ledgerStatus = (row.get("status") or "").strip()
        approved = (row.get("approved_by") or "").strip()
        ruling = (row.get("ruling") or "").strip()
        affected = [code for code in (row.get("affected_cases") or "").split(";") if code]
        blockedAnchors = sorted(set(affected) & blockedAnchorCases)
        placeholders = sorted(set(affected) & placeholderCases)
        if ledgerStatus and ledgerStatus != "未裁定":
            status = _STATUS_CONFIRMED
        elif approved or ruling:
            status = _STATUS_CONFIRMED
        elif blockedAnchors:
            # 真实资料锚点不存在 / 不可核（任务书 §2：不存在或不可授权 ⇒ BLOCKED）。
            status = _STATUS_BLOCKED
        else:
            status = _STATUS_PENDING
        basis: list[str] = []
        if blockedAnchors:
            basis.append("真实资料锚点不可核（R17-N1）：" + ";".join(blockedAnchors))
        if placeholders:
            basis.append("受影响真值占位：" + ";".join(placeholders))
        if not basis:
            basis.append("待业务负责人按现有证据裁定口径/授权")
        rows.append(
            {
                "dispute_code": row["dispute_code"],
                "title": row.get("title", ""),
                "business_owner": row.get("business_owner", ""),
                "status_in_ledger": ledgerStatus,
                "a02_status": status,
                "affected_case_count": row.get("affected_case_count", ""),
                "blocked_case_count": row.get("blocked_case_count", ""),
                "affected_cases": row.get("affected_cases", ""),
                "options": row.get("options", ""),
                "required_to_close": row.get("required_to_close", ""),
                "retest_condition": row.get("retest_condition", ""),
                "ruling": ruling,
                "conclusion": row.get("conclusion", ""),
                "approved_rule_code": row.get("approved_rule_code", ""),
                "approved_by": approved,
                "confirm_dimensions": _CONFIRM_DIMENSIONS.get(row["dispute_code"], ""),
                "blocking_basis": "；".join(basis),
            }
        )
    return rows


# =============================================================================
# 占位状态
# =============================================================================

_PLACEHOLDER_COLUMNS = [
    "case_id",
    "domain",
    "signer_role",
    "truth_placeholder",
    "answerability",
    "evidence_refs",
    "anchor",
    "anchor_status",
    "expected_truth",
    "notes",
    "a02_status",
    "blocked_by",
    "owner",
    "required_to_close",
]


def _buildPlaceholdersStatus() -> list[dict[str, Any]]:
    pending = {row["case_id"]: row for row in _readCsv(_R17 / "pending-signatures.csv")}
    rosterDiff = {row["case_id"]: row for row in _readCsv(_R17 / "roster-diff.csv")}
    anchors = {row["case_id"]: row for row in _readCsv(_R17 / "anchors.csv")}
    cases = {case["case_id"]: case for case in _readCases()}

    rows: list[dict[str, Any]] = []
    for caseId in sorted(pending):
        sign = pending[caseId]
        if (sign.get("truth_placeholder") or "").strip().lower() != "yes":
            continue
        case = cases.get(caseId, {})
        anchor = anchors.get(caseId, {})
        diff = rosterDiff.get(caseId, {})
        anchorStatus = anchor.get("anchor_status", "未登记")
        blocked = []
        if anchorStatus == "blocked_anchor_unverifiable":
            blocked.append("锚点不可核（R17-N1）")
        rows.append(
            {
                "case_id": caseId,
                "domain": case.get("domain", ""),
                "signer_role": sign.get("signer_role", ""),
                "truth_placeholder": sign.get("truth_placeholder", ""),
                "answerability": sign.get("answerability", ""),
                "evidence_refs": ";".join(
                    str(ref) for ref in (case.get("evidence_refs") or [])
                ),
                "anchor": anchor.get("anchor", ""),
                "anchor_status": anchorStatus,
                "expected_truth": ";".join(
                    f"{row.get('metric')}={row.get('value')} "
                    f"{row.get('unit', '')}@{row.get('granularity', '')}".strip()
                    for row in (case.get("expected_rows") or [])
                    if isinstance(row, dict)
                ),
                "notes": case.get("notes", ""),
                "a02_status": _STATUS_BLOCKED,
                "blocked_by": ";".join(blocked) or "真值待业务给出或驳回",
                "owner": diff.get("owner", "") or sign.get("owner", ""),
                "required_to_close": diff.get("required_to_close", ""),
            }
        )
    return rows


def main() -> int:
    _writeCsv("roster-map.csv", _buildRosterMap(), _ROSTER_COLUMNS)
    _writeCsv("disputes-status.csv", _buildDisputesStatus(), _DISPUTE_COLUMNS)
    _writeCsv("placeholders-status.csv", _buildPlaceholdersStatus(), _PLACEHOLDER_COLUMNS)
    return 0


if __name__ == "__main__":
    sys.exit(main())
