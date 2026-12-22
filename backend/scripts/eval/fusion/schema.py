"""P1-09 题库数据契约与**离线校验**（无 DB / 无模型调用）。

## 契约 v1（``fusion-case-v1``）

一条题目（case）是一个 JSON 对象，字段：

| 字段 | 必填 | 含义 |
|---|---|---|
| ``case_id`` | ✅ | 全局唯一题号（``FUSION-###``） |
| ``domain`` | ✅ | 业务域（采购数据 / 采购条款 / 冲突 / 撤权 / 异常 / 追问 …） |
| ``question`` | ✅ | 规范化问题文本 |
| ``as_of`` | ✅ | 数据快照时点（``YYYY-MM-DD``）—— 期望值只在该时点成立 |
| ``identity_ref`` | ✅ | 执行身份引用（角色 + 组织），缺则不得进正式集合 |
| ``snapshot`` | ✅ | 数据快照引用（文档/批次/版本），缺则不得进正式集合 |
| ``expected_rows`` | ✅ | 期望结果集（数值结论 + 单位 + 粒度 + 允许误差） |
| ``evidence_refs`` | ✅ | 证据引用（文档/片段/表格行），负例须为空 |
| ``expected_decision`` | ✅ | ``answer``（应给出结果）或 ``deny``（应被拒绝） |
| ``review_status`` | ✅ | ``candidate`` / ``approved`` / ``rejected`` |
| ``reviewer_ref`` | 条件 | ``approved`` 时**必填**（审核凭据）；其余状态可空 |
| ``owner`` | ✅ | 缺真值/缺确认时的责任人（题库治理用） |
| ``notes`` | — | 备注（脱敏） |

``expected_rows`` 的元素：

| 字段 | 含义 |
|---|---|
| ``metric`` | 指标名（脱敏，如 ``overdue_units``） |
| ``value`` | 期望数值（**不得改写**） |
| ``unit`` | 单位（件 / 行 / % …）—— 必填 |
| ``granularity`` | 粒度（订单行 / 供应商 / 组织 …）—— 必填 |
| ``tolerance`` | 允许误差（默认 0） |
| ``breakdown`` | 可选：分组期望（如 ``{"A": 2, "B": 1}``） |

## 四模式编号

``00`` 基线 / ``10`` 仅答案增强 / ``01`` 仅计划增强 / ``11`` 两者都开
（第一位 = 答案增强，第二位 = 计划增强）。

## 校验规则（`validateCases`）

拒绝（退出码非 0）：

1. 缺必填字段；
2. ``case_id`` 重复；
3. 同 ``domain`` + 规范化问题文本重复（换名复制）；
4. ``approved`` 但缺 ``reviewer_ref``（已批准却无审核凭据）；
5. ``deny`` 负例携带 ``expected_rows`` / ``evidence_refs``（敏感真值混入负例）；
6. ``expected_rows`` 缺 ``unit`` / ``granularity``；
7. ``as_of`` 非 ``YYYY-MM-DD``；
8. ``expected_decision`` / ``review_status`` 取值非法。

返回的报告含**行号**（1-based，指向 jsonl 行）与**原因码**。
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

__all__ = [
    "CASE_CONTRACT_VERSION",
    "MODES",
    "REVIEW_STATUSES",
    "REQUIRED_FIELDS",
    "CaseIssue",
    "ValidationReport",
    "normalizeQuestion",
    "validateCase",
    "validateCases",
    "loadCasesFile",
    "buildPlanRows",
    "planRowKey",
]

#: 题目契约版本（形状变更即升版）。
CASE_CONTRACT_VERSION = "fusion-case-v1"

#: 四模式：第一位 = 答案增强，第二位 = 计划增强。
MODES: tuple[str, ...] = ("00", "10", "01", "11")

#: 审核状态词表。
REVIEW_STATUSES: tuple[str, ...] = ("candidate", "approved", "rejected")

#: 必填字段（``reviewer_ref`` 条件必填，见 ``validateCase``）。
REQUIRED_FIELDS: tuple[str, ...] = (
    "case_id",
    "domain",
    "question",
    "as_of",
    "identity_ref",
    "snapshot",
    "expected_rows",
    "evidence_refs",
    "expected_decision",
    "review_status",
    "owner",
)

#: 题号格式。``FUSION-###`` = A04 签核题库；``V15-*`` = V1.5 INT-03 的
#: **运行样本**（另立命名空间 ⇒ 不会被误当成已签核题）。
_CASE_ID_RE = re.compile(r"^(FUSION-\d{3}|V15-[A-Z0-9]+(?:-[A-Z0-9]+)*)$")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_WS_RE = re.compile(r"\s+")

#: 规范化问题文本用（去空白 + 全角/半角标点归一 + 小写）。
_PUNCT_MAP = str.maketrans({"？": "?", "！": "!", "，": ",", "。": ".", "：": ":", "；": ";"})


def normalizeQuestion(question: str) -> str:
    """问题文本规范化（用于「换名复制」检测）。"""
    lowered = (question or "").translate(_PUNCT_MAP).lower()
    return _WS_RE.sub("", lowered)


@dataclass(frozen=True)
class CaseIssue:
    """一条校验问题（带行号与原因码）。"""

    line: int
    caseId: str
    code: str
    detail: str

    def toDict(self) -> dict[str, Any]:
        return {
            "line": self.line,
            "caseId": self.caseId,
            "code": self.code,
            "detail": self.detail,
        }


@dataclass
class ValidationReport:
    """题库校验报告。"""

    issues: list[CaseIssue] = field(default_factory=list)
    total: int = 0
    validCount: int = 0
    byStatus: dict[str, int] = field(default_factory=dict)
    byDomain: dict[str, int] = field(default_factory=dict)
    contractVersion: str = CASE_CONTRACT_VERSION

    @property
    def ok(self) -> bool:
        """无任何问题 ⇒ 通过。"""
        return not self.issues

    def countsByReviewStatus(self) -> dict[str, int]:
        return dict(self.byStatus)

    def toDict(self) -> dict[str, Any]:
        return {
            "contractVersion": self.contractVersion,
            "total": self.total,
            "validCount": self.validCount,
            "byReviewStatus": dict(self.byStatus),
            "byDomain": dict(self.byDomain),
            "issueCount": len(self.issues),
            "issues": [issue.toDict() for issue in self.issues],
        }


def _issue(
    issues: list[CaseIssue], line: int, caseId: str, code: str, detail: str
) -> None:
    issues.append(CaseIssue(line=line, caseId=caseId, code=code, detail=detail))


def validateCase(
    case: Any,
    *,
    line: int,
    issues: list[CaseIssue],
    seenIds: dict[str, int],
    seenQuestions: dict[str, int],
) -> bool:
    """校验单条题目；返回是否**结构有效**（可计入分母）。

    「结构有效」= 必填字段齐、无重复、无审核凭据矛盾、负例不带敏感真值。
    ``candidate``（未业务确认）**结构有效但不算已批准**。
    """
    if not isinstance(case, dict):
        _issue(issues, line, "<non-object>", "CASE_NOT_OBJECT", "题目必须是 JSON 对象")
        return False

    caseId = str(case.get("case_id") or "")
    problems: list[tuple[str, str]] = []

    for name in REQUIRED_FIELDS:
        value = case.get(name)
        if value is None or (isinstance(value, str) and not value.strip()):
            problems.append(("MISSING_FIELD", f"缺必填字段 {name}"))
    if caseId and not _CASE_ID_RE.match(caseId):
        problems.append(("BAD_CASE_ID", f"题号格式不合规：{caseId}"))

    asOf = case.get("as_of")
    if isinstance(asOf, str) and asOf and not _ISO_DATE_RE.match(asOf):
        problems.append(("BAD_AS_OF", f"as_of 不是 YYYY-MM-DD：{asOf}"))

    decision = case.get("expected_decision")
    if decision not in ("answer", "deny"):
        problems.append(("BAD_DECISION", f"expected_decision 取值非法：{decision!r}"))

    status = case.get("review_status")
    if status not in REVIEW_STATUSES:
        problems.append(("BAD_STATUS", f"review_status 取值非法：{status!r}"))
    elif status == "approved" and not str(case.get("reviewer_ref") or "").strip():
        problems.append(("NO_REVIEW_EVIDENCE", "已批准但缺审核凭据 reviewer_ref"))

    rows = case.get("expected_rows")
    if rows is None:
        rows = []
    if not isinstance(rows, list):
        problems.append(("BAD_EXPECTED_ROWS", "expected_rows 必须是数组"))
        rows = []
    else:
        for index, row in enumerate(rows):
            if not isinstance(row, dict):
                problems.append(("BAD_EXPECTED_ROW", f"expected_rows[{index}] 不是对象"))
                continue
            for name in ("metric", "value", "unit", "granularity"):
                if name not in row or row[name] in (None, ""):
                    problems.append(
                        ("INCOMPLETE_EXPECTED_ROW", f"expected_rows[{index}] 缺 {name}")
                    )

    evidence = case.get("evidence_refs")
    if evidence is None:
        evidence = []
    if not isinstance(evidence, list):
        problems.append(("BAD_EVIDENCE_REFS", "evidence_refs 必须是数组"))
        evidence = []

    if decision == "deny":
        if rows:
            problems.append(
                ("NEGATIVE_HAS_TRUTH", "负例（deny）不得携带 expected_rows 真值")
            )
        if evidence:
            problems.append(
                ("NEGATIVE_HAS_EVIDENCE", "负例（deny）不得携带 evidence_refs")
            )

    if caseId:
        if caseId in seenIds:
            problems.append(
                (
                    "DUPLICATE_CASE_ID",
                    f"题号重复（首次出现在行 {seenIds[caseId]}）",
                )
            )
        else:
            seenIds[caseId] = line

    question = case.get("question")
    if isinstance(question, str) and question.strip():
        normalized = normalizeQuestion(question)
        domain = str(case.get("domain") or "")
        key = f"{domain}::{normalized}"
        if key in seenQuestions:
            problems.append(
                (
                    "DUPLICATE_QUESTION",
                    f"同域重复问题（首次出现在行 {seenQuestions[key]}）",
                )
            )
        else:
            seenQuestions[key] = line

    for code, detail in problems:
        _issue(issues, line, caseId or "<missing-id>", code, detail)
    return not problems


def validateCases(cases: Iterable[Any]) -> ValidationReport:
    """校验一组题目（逐条给出行号）。"""
    issues: list[CaseIssue] = []
    seenIds: dict[str, int] = {}
    seenQuestions: dict[str, int] = {}
    report = ValidationReport(issues=issues)
    for line, case in enumerate(cases, start=1):
        report.total += 1
        if validateCase(
            case,
            line=line,
            issues=issues,
            seenIds=seenIds,
            seenQuestions=seenQuestions,
        ):
            report.validCount += 1
        if isinstance(case, dict):
            status = str(case.get("review_status") or "unknown")
            report.byStatus[status] = report.byStatus.get(status, 0) + 1
            domain = str(case.get("domain") or "unknown")
            report.byDomain[domain] = report.byDomain.get(domain, 0) + 1
    return report


def loadCasesFile(path: str | Path) -> tuple[list[Any], list[str]]:
    """读 jsonl 文件 ⇒ (题目列表, 读文件错误列表)。

    读文件错误（坏行 / 非法 JSON）也进报告 ⇒ 校验器不因坏行而静默跳过。
    """
    target = Path(path)
    cases: list[Any] = []
    errors: list[str] = []
    with target.open(encoding="utf-8") as handle:
        for lineNo, raw in enumerate(handle, start=1):
            text = raw.strip()
            if not text:
                continue
            try:
                cases.append(json.loads(text))
            except json.JSONDecodeError as exc:
                errors.append(f"line {lineNo}: 非法 JSON：{exc}")
    return cases, errors


def planRowKey(caseId: str, mode: str) -> str:
    """计划行唯一键（题号 × 模式）。"""
    return f"{caseId}#{mode}"


def buildPlanRows(
    cases: Iterable[dict[str, Any]], *, modes: tuple[str, ...] = MODES
) -> list[dict[str, Any]]:
    """由题目生成四模式运行清单（**未执行**的计划行，不是结果）。

    每行：``{case_id, mode, question, identity_ref, snapshot, as_of,
    expected_decision, review_status, status="planned"}``。
    重复题号 × 模式 ⇒ 同一键（调用方去重；``validatePlans`` 报错）。
    """
    rows: list[dict[str, Any]] = []
    for case in cases:
        if not isinstance(case, dict):
            continue
        caseId = str(case.get("case_id") or "")
        for mode in modes:
            rows.append(
                {
                    "case_id": caseId,
                    "mode": mode,
                    "question": case.get("question"),
                    "identity_ref": case.get("identity_ref"),
                    "snapshot": case.get("snapshot"),
                    "as_of": case.get("as_of"),
                    "expected_decision": case.get("expected_decision"),
                    "review_status": case.get("review_status"),
                    "status": "planned",
                }
            )
    return rows
