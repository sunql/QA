"""合同条款事实入图编排（批 5a Task 3）。

设计（spec §模型）：

```
(:Contract {key: document_id})                     # 文档级锚点
    -[:EVIDENCED_BY {documentId, versionId, pageNumber, blockIds, evidenceHash}]->
(:Fact {key: fact_key, factType, name, clauseType, amount, date, counterparty})
```

- **事实节点跨文档共享**：``fact_key`` 是业务语义键（Task 2 ``buildFactKey``），
  与文档无关 ⇒ 多份文档指向同一 Fact；
- **证据边承载文档维度锚点**；同一文档重复发布 MERGE 同一条边（不重复计数）；
- **只有 ACCEPTED 入图**（REJECTED / NEEDS_EVIDENCE 永不入图）。

写路径复用 Task 1 原语（``upsertFactNode`` / ``linkFactEvidence`` /
``deleteFactNode``）。同步驱动调用统一走 ``asyncio.to_thread``，不阻塞事件循环。
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any

from app.infrastructure import neo4j_client as neo4j

logger = logging.getLogger(__name__)

FACT_TYPE_CLAUSE = "clause"
CONTRACT_LABEL = "Contract"
DOCUMENT_SOURCE = "document_catalog"
MSG_GRAPH_COMPENSATION_FAILED = "条款事实图写入失败后补偿删除失败（key=%s）：%s"
MSG_FACT_ATTRIBUTE_CONFLICT = (
    "事实属性冲突（不仲裁，保留本次证据）：key=%s field=%s existing=%r incoming=%r"
)

#: 写前与既有事实比较的冲突字段（金额/日期/对方/条款类型）。
_CONFLICT_FIELDS = ("clauseType", "amount", "date", "counterparty")


@dataclass(frozen=True, slots=True)
class FactGraphPayload:
    """入图快照：事实节点（共享）+ 该文档的证据边（文档维度锚点）。"""

    factKey: str
    documentId: str
    documentName: str | None
    title: str
    versionId: int
    pageNumber: int | None
    blockIds: list[Any]
    clauseType: str
    amount: str | None
    date: str | None
    counterparty: str | None
    evidenceHash: str
    factType: str = FACT_TYPE_CLAUSE


@dataclass(frozen=True, slots=True)
class FactGraphWriteResult:
    """一次图写入的结果快照（补偿决策依据）。"""

    factKey: str
    documentId: str
    versionId: int
    #: 写入前事实节点是否已存在（True = 上次已成功发布；补偿绝不能删它）
    wasPreExisting: bool
    #: 写入前该 (documentId, versionId) 的证据边是否已存在（True ⇒ 补偿绝不能删它）
    evidenceWasPreExisting: bool


def buildFactGraphPayload(
    candidate: Any, *, documentId: str, documentName: str | None, documentType: str
) -> FactGraphPayload:
    """候选 → 事实入图快照（事实键由 Task 2 的 ``buildFactKey`` 计算）。

    ``clauseOrdinal=candidate.id`` 是硬要求：无条款号时同文档不同条款不得
    塌成同一个事实键（跨文档不共享，语义安全兜底）。
    """
    from app.services.contract_clause_service import buildFactKey

    factKey = buildFactKey(
        contractNo=getattr(candidate, "contract_no", None),
        counterparty=getattr(candidate, "counterparty", None),
        documentType=documentType,
        documentId=documentId,
        clauseNo=getattr(candidate, "clause_no", None),
        clauseOrdinal=getattr(candidate, "id", None),
    )
    return FactGraphPayload(
        factKey=factKey,
        documentId=documentId,
        documentName=documentName,
        title=candidate.title,
        versionId=candidate.version_id,
        pageNumber=candidate.page_number,
        blockIds=list(candidate.block_ids or []),
        clauseType=candidate.clause_type,
        amount=candidate.amount,
        date=candidate.effective_date,
        counterparty=candidate.counterparty,
        evidenceHash=candidate.content_hash,
    )


def _warnOnFactConflict(payload: FactGraphPayload, existing: dict[str, Any]) -> None:
    """既有事实与本次候选属性冲突 ⇒ warning（不仲裁、不阻止入图）。"""
    for field in _CONFLICT_FIELDS:
        existingValue = existing.get(field)
        incomingValue = getattr(payload, field)
        if (
            existingValue is not None
            and incomingValue is not None
            and existingValue != incomingValue
        ):
            logger.warning(
                MSG_FACT_ATTRIBUTE_CONFLICT,
                payload.factKey,
                field,
                existingValue,
                incomingValue,
            )


def _deleteFactIfNoEvidence(factKey: str) -> bool:
    """删事实**仅当实时计数已归零**（或无节点）。返回是否真的删了节点。

    stale 快照的竞态防护：写前探测 ``wasPreExisting=False`` 之后，另一份文档
    可能已给同一事实加上兄弟证据并提交；此时无条件删事实会连带删掉兄弟边
    （其候选 ACCEPTED 但图里已无证据）。因此删事实前必须实时复查计数。
    """
    live = neo4j.getFactNode(factKey)
    if live is None:
        return False
    if int(live.get("evidenceCount") or 0) > 0:
        return False
    return neo4j.deleteFactNode(factKey) > 0


async def removeFactIfNoEvidenceFromGraph(factKey: str) -> bool:
    """异步入口：仅当事实已无任何证据时删除节点（补偿用）。"""
    return await asyncio.to_thread(_deleteFactIfNoEvidence, factKey)


def _compensateFailedFactWrite(
    payload: FactGraphPayload,
    *,
    wasPreExisting: bool,
    evidenceWasPreExisting: bool,
) -> None:
    """图写中途失败：只回滚**本次新增**的边/事实，预存在的一概不动。

    - 证据边本次新增 ⇒ 删这条边（``deleteFactEvidence`` 在计数归零时自动删
      事实）；
    - 事实本次新建 ⇒ **实时复查计数**，仅在已无任何证据时删事实；
      并发写入的兄弟证据（stale 快照）必须保留；
    - 两者都预存在 ⇒ 无补偿。
    """
    if not evidenceWasPreExisting:
        try:
            neo4j.deleteFactEvidence(
                payload.factKey,
                documentId=payload.documentId,
                versionId=payload.versionId,
            )
        except Exception as exc:  # noqa: BLE001 - 补偿边界：绝不覆盖原始异常
            logger.warning(
                MSG_GRAPH_COMPENSATION_FAILED, payload.factKey, exc, exc_info=True
            )
    if not wasPreExisting:
        try:
            _deleteFactIfNoEvidence(payload.factKey)
        except Exception as exc:  # noqa: BLE001 - 补偿边界：绝不覆盖原始异常
            logger.warning(
                MSG_GRAPH_COMPENSATION_FAILED, payload.factKey, exc, exc_info=True
            )


def _writeFactGraph(payload: FactGraphPayload) -> FactGraphWriteResult:
    """Contract 锚点 → Fact 节点 → EVIDENCED_BY 证据边。

    写前探测事实与证据边是否已存在（补偿决策依据）。中途失败 ⇒ 精确回滚
    本次新增的证据边 / 事实，预存在的边与事实属性一律不动。
    """
    neo4j.ensureFactKeyConstraint()  # 幂等；内部失败只 warning，不阻断图写
    existingFact = neo4j.getFactNode(payload.factKey)
    wasPreExisting = existingFact is not None
    evidenceWasPreExisting = (
        neo4j.getFactEvidence(
            payload.factKey,
            documentId=payload.documentId,
            versionId=payload.versionId,
        )
        is not None
    )
    if existingFact is not None:
        _warnOnFactConflict(payload, existingFact)
    try:
        neo4j.upsertBusinessEntityNode(
            label=CONTRACT_LABEL,
            key=payload.documentId,
            code=payload.documentId,
            name=payload.documentName,
            source=DOCUMENT_SOURCE,
        )
        neo4j.upsertFactNode(
            payload.factKey,
            name=payload.title,
            factType=payload.factType,
            properties={
                "clauseType": payload.clauseType,
                "amount": payload.amount,
                "date": payload.date,
                "counterparty": payload.counterparty,
            },
        )
        neo4j.linkFactEvidence(
            payload.factKey,
            documentId=payload.documentId,
            documentLabel=CONTRACT_LABEL,
            documentKey=payload.documentId,
            evidence={
                "documentId": payload.documentId,
                "versionId": payload.versionId,
                "pageNumber": payload.pageNumber,
                "blockIds": payload.blockIds,
                "evidenceHash": payload.evidenceHash,
                # 文档维度的内容属性：引用内容必须与锚点同源（跨密级不泄漏
                # 首个发布文档的 title/金额/相对方）。读取侧只对整条边全缺
                # 内容属性的真 legacy 边回落事实节点；本路径每字段都应写入
                # （None 在 Cypher SET += 中会丢属性 ⇒ 读侧按「该文档无此项」处理）。
                "title": payload.title,
                "clauseType": payload.clauseType,
                "amount": payload.amount,
                "date": payload.date,
                "counterparty": payload.counterparty,
            },
        )
    except Exception:
        _compensateFailedFactWrite(
            payload,
            wasPreExisting=wasPreExisting,
            evidenceWasPreExisting=evidenceWasPreExisting,
        )
        raise
    return FactGraphWriteResult(
        factKey=payload.factKey,
        documentId=payload.documentId,
        versionId=payload.versionId,
        wasPreExisting=wasPreExisting,
        evidenceWasPreExisting=evidenceWasPreExisting,
    )


async def publishFactToGraph(payload: FactGraphPayload) -> FactGraphWriteResult:
    """异步入口（同步驱动放线程池）。失败向上抛 ⇒ 复核 fail-closed。"""
    return await asyncio.to_thread(_writeFactGraph, payload)


async def removeFactFromGraph(factKey: str) -> int:
    """删除单个事实节点（DETACH DELETE 连带证据边），返回删除的事实数。

    用于「事实也是本次新建、图已写、DB commit 失败」的 best-effort 补偿：
    保证红线「只有 ACCEPTED 入图」不被半成功破坏。Contract 节点是文档级
    锚点，**不在此回滚**（删文档清理负责）。
    """
    return await asyncio.to_thread(neo4j.deleteFactNode, factKey)


async def removeFactEvidenceFromGraph(
    factKey: str, *, documentId: str, versionId: int
) -> int:
    """删除单条证据边（事实计数 −1、归零删事实），返回删除的事实数。

    用于「事实预存在、仅本次新增证据边且 commit 失败」的精确补偿：
    只撤本次边，既有事实与其他文档证据不动。
    """
    return await asyncio.to_thread(
        neo4j.deleteFactEvidence,
        factKey,
        documentId=documentId,
        versionId=versionId,
    )
