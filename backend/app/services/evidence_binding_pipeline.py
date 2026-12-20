"""V1.4 A03.01：把「结论 ↔ 证据 ↔ 执行步骤 ↔ SQL 引用 ↔ 资产/版本」在**生产**上接通。

背景（V1.3 #234 交付后的事实）
------------------------------
V1.3 把整套机制做出来了（证据信封 / 结论绑定 / 定位符 / 结论↔证据映射），
但**生产链路上没有任何一环被接上**（绑定链地图已固化）：

======================  ==========================================
符号                    生产调用方
======================  ==========================================
``bindClaimEvidence``   无（仅单测）
``buildClaimMap``       无
``persistDocumentEvidence`` 无（仅单测）
``resolveLocatorForBlocks`` 无
``GET /evidences/{id}/target`` 前端零引用
======================  ==========================================

本模块是那次**接线**：一个**带开关**的绑定入口，让生产链路（Chat 多步 /
文档问答 / 页学习链）能真的写出「结论 ↔ 证据」绑定行。

开关（三档，**默认 legacy = 上线等价旧行为**）
-------------------------------------------
``V14_A03_BINDING_MODE``：总闸（``legacy`` / ``shadow`` / ``candidate``）。

- ``legacy``（默认）：**不写任何绑定行** ⇒ 与 V1.3 行为逐字一致；
- ``shadow``：算出「本该绑什么」并记进**执行上下文的证据收集器**，
  **不写库** ⇒ 可在不落库的前提下核对接线是否正确；
- ``candidate``：真写绑定行。

逐入口覆盖：``V14_A03_BINDING_MODE_<SCOPE>``（``CHAT`` / ``DOC_QA`` /
``WIKI``）—— 优先于总闸，便于逐条灰度。

未知取值按 ``legacy`` 处理（安全默认：宁可不绑，不可乱绑）。

两种结论
--------
- **wiki 结论**（页学习链）：``claim_id`` 指向 ``knowledge_claim.id``；
- **问答结论**（Chat / 文档问答）：没有 wiki 行可指 ⇒ ``claim_id`` 为 NULL，
  由 ``session_id`` + ``execution_id`` + ``step_id`` 定位
  （结论正文在 ``session_message.content``）。

⚠️ 绑定**永远不改变问答/文档问答的对外行为**（不改回答文本、不改引用帧、
不改 SSE）—— 本模块只写**证据与绑定**这些「事后可查」的表。
"""

from __future__ import annotations

import logging
import os
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.claim_evidence_service import (
    BINDING_ROLES,
    ClaimEvidenceBindingError,
    bindClaimEvidence,
    bindExecutionEvidence,
    resolveBindingContext,
)
from app.services.execution_context import recordEvidenceEntry

logger = logging.getLogger(__name__)

__all__ = [
    "BINDING_MODE_CANDIDATE",
    "BINDING_MODE_LEGACY",
    "BINDING_MODE_SHADOW",
    "BINDING_SCOPE_CHAT",
    "BINDING_SCOPE_DOC_QA",
    "BINDING_SCOPE_WIKI",
    "BindingOutcome",
    "bindConclusionEvidence",
    "bindingModeFor",
    "bindingModeOf",
]

#: 不写绑定行（旧行为）。
BINDING_MODE_LEGACY = "legacy"
#: 只记录意图，不写库。
BINDING_MODE_SHADOW = "shadow"
#: 真写绑定行。
BINDING_MODE_CANDIDATE = "candidate"

VALID_BINDING_MODES = frozenset(
    {BINDING_MODE_LEGACY, BINDING_MODE_SHADOW, BINDING_MODE_CANDIDATE}
)

#: Chat（同步 / 流式 / 多步）。
BINDING_SCOPE_CHAT = "CHAT"
#: 文档问答（doc_qa）。
BINDING_SCOPE_DOC_QA = "DOC_QA"
#: 页学习链（wiki 编译 / 结论抽取）。
BINDING_SCOPE_WIKI = "WIKI"

#: 总闸环境变量。
FLAG_BINDING_MODE = "V14_A03_BINDING_MODE"

#: 逐入口环境变量（优先于总闸）。
_SCOPE_FLAG_ENV: dict[str, str] = {
    BINDING_SCOPE_CHAT: "V14_A03_BINDING_MODE_CHAT",
    BINDING_SCOPE_DOC_QA: "V14_A03_BINDING_MODE_DOC_QA",
    BINDING_SCOPE_WIKI: "V14_A03_BINDING_MODE_WIKI",
}

#: 影子模式下记进证据收集器的痕迹种类。
EVIDENCE_KIND_BINDING_SHADOW = "v14_a03.binding.shadow"
#: 真写模式下记进证据收集器的痕迹种类。
EVIDENCE_KIND_BINDING_APPLIED = "v14_a03.binding.applied"


@dataclass(frozen=True)
class BindingOutcome:
    """一次绑定尝试的结果（不可变）。

    ``applied`` = True ⇒ 绑定行**已写**（或已存在，幂等）；
    ``applied`` = False ⇒ **没写**（legacy / shadow / 被拒），``reason`` 说明为什么。
    """

    applied: bool
    reason: str
    bindingId: int | None = None
    created: bool = False
    detail: str | None = None


def _normalizeMode(raw: str | None) -> str:
    """环境变量取值 ⇒ 合法模式（未知 ⇒ ``legacy``，安全默认）。"""
    value = (raw or "").strip().lower()
    return value if value in VALID_BINDING_MODES else BINDING_MODE_LEGACY


def bindingModeOf(scope: str | None = None) -> str:
    """该入口当前的绑定模式。

    逐入口开关优先于总闸；都没有 ⇒ ``legacy``。
    """
    if scope is not None:
        envName = _SCOPE_FLAG_ENV.get(scope)
        if envName is not None:
            raw = os.environ.get(envName)
            if raw is not None and raw.strip():
                return _normalizeMode(raw)
    return _normalizeMode(os.environ.get(FLAG_BINDING_MODE))


def bindingModeFor(scope: str) -> str:
    """``bindingModeOf`` 的别名（语义更清楚：按入口取模式）。"""
    return bindingModeOf(scope)


async def bindConclusionEvidence(
    session: AsyncSession,
    *,
    evidenceId: int,
    role: str,
    scope: str,
    claimId: int | None = None,
    sessionId: str | None = None,
    executionId: uuid.UUID | None = None,
    stepId: str | None = None,
    autoCommit: bool = True,
) -> BindingOutcome:
    """把一条证据绑到结论上（**带开关**的生产入口）。

    - ``claimId`` 非空 ⇒ **wiki 结论**（走 ``bindClaimEvidence``）；
    - ``claimId`` 为空 ⇒ **问答结论**（走 ``bindExecutionEvidence``，
      结论由 ``sessionId`` + ``executionId`` + ``stepId`` 定位）。

    行为按 :func:`bindingModeOf` 分三档：

    - ``legacy`` ⇒ 不写（返回 ``applied=False, reason="legacy_mode"``）；
    - ``shadow`` ⇒ 记意图到证据收集器，不写库；
    - ``candidate`` ⇒ 真写。

    ⚠️ **绑定失败不抛异常**（返回 ``applied=False`` + 原因）：绑定是「事后
    可查」的旁路能力，不得把主链路（问答 / 检索 / 学习）带崩。
    """
    if role not in BINDING_ROLES:
        return BindingOutcome(
            applied=False, reason="rejected", detail=f"未知的绑定角色：{role}"
        )

    mode = bindingModeOf(scope)
    executionId, stepId = resolveBindingContext(
        executionId=executionId, stepId=stepId
    )

    if mode == BINDING_MODE_LEGACY:
        return BindingOutcome(applied=False, reason="legacy_mode")

    if mode == BINDING_MODE_SHADOW:
        recordEvidenceEntry(
            EVIDENCE_KIND_BINDING_SHADOW,
            {
                "scope": scope,
                "claimId": claimId,
                "sessionId": sessionId,
                "executionId": str(executionId) if executionId else None,
                "stepId": stepId,
                "evidenceId": evidenceId,
                "role": role,
            },
        )
        return BindingOutcome(applied=False, reason="shadow_mode")

    try:
        if claimId is not None:
            result = await bindClaimEvidence(
                session,
                claimId=claimId,
                evidenceId=evidenceId,
                role=role,
                executionId=executionId,
                stepId=stepId,
                autoCommit=autoCommit,
            )
        else:
            result = await bindExecutionEvidence(
                session,
                evidenceId=evidenceId,
                role=role,
                sessionId=sessionId,
                executionId=executionId,
                stepId=stepId,
                autoCommit=autoCommit,
            )
    except ClaimEvidenceBindingError as exc:
        logger.info(
            "结论↔证据绑定被拒（scope=%s reason=%s）", scope, exc.reason
        )
        return BindingOutcome(
            applied=False, reason=exc.reason, detail=str(exc)
        )
    except Exception as exc:  # noqa: BLE001 - 旁路能力不得带崩主链路
        logger.warning(
            "结论↔证据绑定异常（scope=%s）", scope, exc_info=True
        )
        return BindingOutcome(applied=False, reason="error", detail=str(exc))

    recordEvidenceEntry(
        EVIDENCE_KIND_BINDING_APPLIED,
        {
            "scope": scope,
            "claimId": claimId,
            "sessionId": sessionId,
            "executionId": str(executionId) if executionId else None,
            "stepId": stepId,
            "evidenceId": evidenceId,
            "role": role,
            "created": result.created,
        },
    )
    return BindingOutcome(
        applied=True,
        reason="applied",
        bindingId=result.binding.id,
        created=result.created,
    )


def describeBindingOutcome(outcome: BindingOutcome) -> dict[str, Any]:
    """绑定结果 ⇒ 可写进报告的字典（不可变副本）。"""
    return {
        "applied": outcome.applied,
        "reason": outcome.reason,
        "bindingId": outcome.bindingId,
        "created": outcome.created,
        "detail": outcome.detail,
    }
