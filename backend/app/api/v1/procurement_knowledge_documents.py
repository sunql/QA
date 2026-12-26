"""M2-3 采购文档检索：`POST /api/v1/procurement/knowledge/documents/search`。

设计稿 §8.3：`query / documentTypes[] / entityKeys[] / effectiveAt / topK` ⇒
`list[KnowledgeEvidenceRead]`（kind=DOCUMENT，security/sourceRef/validAt 回填）。
检索链路复用 `RagService.searchDocuments`（Milvus + Task 4.3 密级闸）；
编排过滤与证据映射在 `services/knowledge/document_search`（可注入 searchFn）。

V1.3 A01（统一知识检索接入）
----------------------------
检索**统一走** `services/knowledge/entry_adapter.retrieveEntryEvidence`：

- 旁路开关（``PROCUREMENT_DOCUMENTS_UNIFIED``）**默认关** ⇒ 走旧检索路径，
  **响应逐字不变**；
- 旁路开关打开 ⇒ 走统一编排（一次 scope + 有预算 + 融合排序）。

**路由注册门禁不变**：本 router 由 `main.py` 在 `ENABLE_KNOWLEDGE_FACADE` 打开时
才注册（关 ⇒ 整组 404）—— 本包**不动**该开关（保持默认关）。
**请求参数约束不变**：`topK ≤ 20` / `documentTypes ≤ 10` / `entityKeys ≤ 20`
（模型层约束原样保留）。

V1.4 A01.03（入口真正消费返回值）
--------------------------------
响应**体不变**；新增两个**响应头**承载检索状态：

| 头 | 取值 | 语义 |
|---|---|---|
| `X-Retrieval-Status` | `OK` / `NOT_VISIBLE` / `INCOMPLETE` | 对外词表（**DENIED 与 EMPTY 同词** ⇒ 不泄露存在性） |
| `X-Retrieval-Incomplete` | `1` / `0` | 结果是否**可能不完整**（超时/降级/预算封顶） |

⚠️ 为什么放**头**不放体：体是冻结契约（`list[KnowledgeEvidenceRead]`）⇒ 放体就是
破坏性变更；头是**增量**的，且前端/调用方可以只读不解释。
"""

from __future__ import annotations

from datetime import date, datetime

from fastapi import APIRouter, Depends, Response
from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getCurrentUser, getDb
from app.domain.knowledge_schemas import (
    MAX_QUESTION_LENGTH,
    KnowledgeEvidenceRead,
)
from app.domain.schemas import CamelModel
from app.services.execution_context import (
    ENTRY_API_KNOWLEDGE,
    enterExecutionContext,
    newExecutionContext,
    resetExecutionContext,
)
from app.services.knowledge.entry_adapter import (
    ENTRY_API,
    publicStatusOf,
    retrieveEntryEvidence,
)
from app.services.retrieval_port_binding import ROUTE_API, retrieveForPhase

router = APIRouter(tags=["procurement-knowledge"])


class ProcurementDocumentSearchRequest(CamelModel):
    """文档检索请求体（独立模型——知识查询基类的 channels/scope 等字段与本端点无关）。"""

    question: str = Field(min_length=1, max_length=MAX_QUESTION_LENGTH)
    documentTypes: list[str] = Field(default_factory=list, max_length=10)
    entityKeys: list[str] = Field(default_factory=list, max_length=20)
    effectiveAt: date | None = None
    #: 请求业务时点（V1.5.2 INT-01；关联有效期判定）。未带时区按业务时区解释。
    validityAt: datetime | None = None
    topK: int = Field(default=5, ge=1, le=20)


@router.post(
    "/documents/search",
    response_model=list[KnowledgeEvidenceRead],
)
async def searchProcurementKnowledgeDocuments(
    response: Response,
    body: ProcurementDocumentSearchRequest,
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> list[KnowledgeEvidenceRead]:
    """采购文档检索：密级闸 + 类型/实体/生效期过滤，证据带完整溯源契约。"""
    response.headers["Cache-Control"] = "no-store"
    # V1.4 A02.01：检索统一走 A02 的 ``RetrievalPort`` 绑定层（默认关 ⇒
    # 参数与调用点逐字不变 ⇒ 响应逐字不变）；并在**本次执行上下文**里记
    # 「api:answer」阶段计数 ⇒ 可对账「这个入口检索了几次」。
    contextToken = enterExecutionContext(
        newExecutionContext(entry=ENTRY_API_KNOWLEDGE, subject=user.userId)
    )
    try:
        retrieval = await retrieveForPhase(
            session,
            user,
            entry=ENTRY_API,
            routeEntry=ROUTE_API,
            question=body.question,
            topK=body.topK,
            entityKeys=body.entityKeys,
            documentTypes=body.documentTypes,
            effectiveAt=body.effectiveAt,
            validityAt=body.validityAt,
            retrievalFn=retrieveEntryEvidence,
        )
    finally:
        resetExecutionContext(contextToken)
    # V1.4 A01.03：**入口必须真正消费返回值** ⇒ 把检索状态放进**响应头**。
    # ⚠️ 响应**体不变**（仍是 `list[KnowledgeEvidenceRead]` ⇒ 对外契约零破坏）。
    # ⚠️ 对外状态用**词表**（`OK` / `NOT_VISIBLE` / `INCOMPLETE`）⇒
    # 「无权（DENIED）」与「无命中（EMPTY）」**同词** ⇒ 不泄露对象存在性；
    # 只有「结果可能不完整」会被单独标出来（那是本系统自己的故障，不是存在性信号）。
    response.headers["X-Retrieval-Status"] = publicStatusOf(retrieval)
    response.headers["X-Retrieval-Incomplete"] = "1" if retrieval.incomplete else "0"
    return list(retrieval.evidence)
