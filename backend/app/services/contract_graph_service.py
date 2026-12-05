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
    #: 写入前事实节点是否已存在（True = 上次已成功发布；补偿绝不能删它）
    wasPreExisting: bool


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


def _writeFactGraph(payload: FactGraphPayload) -> FactGraphWriteResult:
    """Contract 锚点 → Fact 节点 → EVIDENCED_BY 证据边。

    中途失败（Fact MERGE 之后）⇒ 若事实节点是本次新建，best-effort 删除
    （连带证据边），避免「图里有未 ACCEPTED 的孤儿事实」。
    """
    neo4j.ensureFactKeyConstraint()  # 幂等；内部失败只 warning，不阻断图写
    wasPreExisting = neo4j.getFactNode(payload.factKey) is not None
    factUpserted = False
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
        factUpserted = True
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
            },
        )
    except Exception:
        if factUpserted and not wasPreExisting:
            _deleteFactQuietly(payload.factKey)
        raise
    return FactGraphWriteResult(
        factKey=payload.factKey, wasPreExisting=wasPreExisting
    )


def _deleteFactQuietly(factKey: str) -> None:
    """best-effort 删除本次新建事实（连边）；失败只 warning（原始异常继续抛）。"""
    try:
        neo4j.deleteFactNode(factKey)
    except Exception as exc:  # noqa: BLE001 - 补偿边界：绝不覆盖原始写图异常
        logger.warning(MSG_GRAPH_COMPENSATION_FAILED, factKey, exc, exc_info=True)


async def publishFactToGraph(payload: FactGraphPayload) -> FactGraphWriteResult:
    """异步入口（同步驱动放线程池）。失败向上抛 ⇒ 复核 fail-closed。"""
    return await asyncio.to_thread(_writeFactGraph, payload)


async def removeFactFromGraph(factKey: str) -> int:
    """删除单个事实节点（DETACH DELETE 连带证据边），返回删除数。

    用于「图已写、DB commit 失败」的 best-effort 补偿：保证红线
    「只有 ACCEPTED 入图」不被半成功破坏。Contract 节点是文档级节点，
    **不在此回滚**（删文档清理负责）。
    """
    return await asyncio.to_thread(neo4j.deleteFactNode, factKey)
