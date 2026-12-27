"""GOV-01 · V1.5.2 —— 反馈 ↔ 质量问题**受权关联**（B4 交 D3 的回链参数与关系判定）。

为什么单独成模块
----------------
D3（OPS-01 反馈追踪）与 B4（GOV-01 质量台账）**两端共用**同一把回链尺子：

- **回链参数**（``gov01-quality-link/v1``）：``objectKey`` / ``versionKey`` /
  ``executionId`` / ``caseId`` / ``issueId`` ⇒ 反馈页 → 质量页的定位参数；
- **关系判定**：同一对象键命中**不能证明因果** ⇒ 必须区分
  - ``CONFIRMED`` = **经确认的整改关联**：问题证据里**显式**写了该执行号 /
    该反馈案件号（``evidence.executionId`` / ``evidence.feedbackCaseId``）；
  - ``POSSIBLE`` = **可能相关**：仅对象键相同（或仅执行号版本相同）——
    不得当作根因 / 已确认整改。

同对象不同版本
--------------
去重粒度是 ``(object_key, rule_key, version_key)`` ⇒ 同一对象可以有**多个版本**
的问题行。本模块给出 ``versionMatch``（版本键是否等于当前执行的答案版本
``exec:<executionId>``）⇒ 另一个版本的问题**只列为可能相关**，不会被误认成
「本次执行对应的整改关联」。

⚠️ **禁止按标题或数字匹配**：只认对象键、版本键与证据里的**显式标识**
（执行号 / 案件号），不做标题关键字匹配，也不拿 issue id 当关联键。

⚠️ **授权不在本模块**：本模块只做**关系判定与参数拼装**；调用方必须先用
各自的可见性口径裁剪（反馈追踪 = admin-only；质量台账 = owner-based ACL），
否则「无权对象不返回标题、数量、版本或链接」会被绕过。
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

from app.services.gov_quality.object_key import KIND_ANSWER

#: 回链参数协议版本（交 D3 / 前端共用）。
LINK_PROTOCOL_VERSION = "gov01-quality-link/v1"

#: 关系：经确认的整改关联（证据显式回链）。
RELATION_CONFIRMED = "CONFIRMED"
#: 关系：可能相关（仅同对象键 / 同对象不同版本命中，未经确认）。
RELATION_POSSIBLE = "POSSIBLE"

#: 质量联查面板页面路由（回链参数挂在 ``tab=governanceQuality`` 之后）。
QUALITY_PATH = "/data-quality?tab=governanceQuality"

#: 答案对象键的 kind 前缀（``answer:<executionId>``）。
_ANSWER_PREFIX = f"{KIND_ANSWER}:"

#: 证据里可承载**显式**执行号的键（标识级，不含正文）。
_EXECUTION_ID_KEYS = ("executionId", "execution_id")
#: 证据里可承载**显式**反馈案件号的键。
_CASE_ID_KEYS = ("feedbackCaseId", "feedback_case_id")


def executionVersionKey(executionId: str) -> str:
    """一次执行的**答案版本键**（``exec:<executionId>``，与 ``checks`` 同口径）。"""
    return f"exec:{executionId}"


def answerExecutionId(objectKey: str) -> str | None:
    """从 ``answer:<code>`` 对象键取出 code（不是执行号则返回 ``None``）。

    ⚠️ 只做**格式**取码，不假设它就是执行号：``answer:<pageId>#<claimId>``
    这类 Wiki 结论键也走同一个 kind ⇒ 调用方仍须用取值结果去**精确查**
    ``ai_application_run.execution_id``，查不到就不能声称「原运行」。
    """
    if not objectKey.startswith(_ANSWER_PREFIX):
        return None
    code = objectKey[len(_ANSWER_PREFIX) :].strip()
    if not code or "#" in code:
        return None
    return code


def explicitExecutionId(issue: Any) -> str | None:
    """问题证据里的**显式**执行号（没有 ⇒ ``None``，不猜）。"""
    evidence = issue.evidence if isinstance(issue.evidence, dict) else {}
    for key in _EXECUTION_ID_KEYS:
        value = evidence.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def explicitCaseId(issue: Any) -> int | None:
    """问题证据里的**显式**反馈案件号（没有 ⇒ ``None``，不猜）。"""
    evidence = issue.evidence if isinstance(issue.evidence, dict) else {}
    for key in _CASE_ID_KEYS:
        value = evidence.get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            return value
    return None


def classifyIssueLink(
    issue: Any,
    *,
    executionId: str,
    caseId: int | None = None,
    objectKey: str | None = None,
) -> dict[str, Any]:
    """判定一条问题与某次执行 / 反馈案件的关联强度（**不可变**结果字典）。

    - ``relation``：``CONFIRMED`` / ``POSSIBLE``；
    - ``versionMatch``：问题版本键是否等于该执行的答案版本 ``exec:<executionId>``；
    - ``matchedBy``：命中的依据（``evidence.executionId`` / ``evidence.feedbackCaseId`` /
      ``objectKey``）—— 没有显式依据时只有 ``objectKey``。
    """
    matchedBy: list[str] = []
    explicitExec = explicitExecutionId(issue)
    if explicitExec is not None and explicitExec == executionId:
        matchedBy.append("evidence.executionId")
    explicitCase = explicitCaseId(issue)
    if caseId is not None and explicitCase is not None and explicitCase == caseId:
        matchedBy.append("evidence.feedbackCaseId")
    if objectKey is not None and issue.object_key == objectKey:
        matchedBy.append("objectKey")
    confirmed = "evidence.executionId" in matchedBy or "evidence.feedbackCaseId" in matchedBy
    versionMatch = issue.version_key in (
        executionVersionKey(executionId),
        executionId,
    )
    return {
        "relation": RELATION_CONFIRMED if confirmed else RELATION_POSSIBLE,
        "versionMatch": versionMatch,
        "matchedBy": matchedBy,
    }


def buildBackLink(
    *,
    objectKey: str,
    versionKey: str | None = None,
    executionId: str | None = None,
    caseId: int | None = None,
    issueId: int | None = None,
) -> dict[str, Any]:
    """拼装 B4 回链参数（反馈页 → 质量页；两端共用同一字段口径）。

    返回脱敏参数与可直接导航的 ``path``（挂在 ``/data-quality?tab=governanceQuality``）。
    """
    params: dict[str, str] = {"objectKey": objectKey}
    if versionKey:
        params["versionKey"] = versionKey
    if executionId:
        params["executionId"] = executionId
    if caseId is not None:
        params["caseId"] = str(caseId)
    if issueId is not None:
        params["issueId"] = str(issueId)
    query = urlencode(params)
    return {
        "protocolVersion": LINK_PROTOCOL_VERSION,
        "objectKey": objectKey,
        "versionKey": versionKey,
        "executionId": executionId,
        "caseId": caseId,
        "issueId": issueId,
        "path": f"{QUALITY_PATH}&{query}" if query else QUALITY_PATH,
    }


def issueBackLink(issue: Any, *, caseId: int | None = None) -> dict[str, Any]:
    """从问题行拼回链参数（问题页 → 反馈页 / 原运行共用的标识口径）。"""
    executionId = explicitExecutionId(issue)
    if executionId is None:
        executionId = answerExecutionId(issue.object_key)
    return buildBackLink(
        objectKey=issue.object_key,
        versionKey=issue.version_key,
        executionId=executionId,
        caseId=caseId,
        issueId=issue.id,
    )


__all__ = [
    "LINK_PROTOCOL_VERSION",
    "QUALITY_PATH",
    "RELATION_CONFIRMED",
    "RELATION_POSSIBLE",
    "answerExecutionId",
    "buildBackLink",
    "classifyIssueLink",
    "executionVersionKey",
    "explicitCaseId",
    "explicitExecutionId",
    "issueBackLink",
]
