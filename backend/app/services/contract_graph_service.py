"""合同条款证据入图编排（批 4a Task 5）。

设计（spec §证据节点模型）：

- **Clause 节点**：``key = {document_id}:{clause_no or candidate.id}``；
  属性 ``documentId/versionId/pageNumber/blockIds/clauseType/amount/date/
  counterparty`` ⇒ 图内属性直达追溯（不靠跨库 join）；
- **事实关系**：``Contract—[HAS_CLAUSE {evidenceHash, versionId}]→Clause``；
- **只有 ACCEPTED 入图**（REJECTED / NEEDS_EVIDENCE 永不入图）；MERGE 幂等。

写路径复用既有白名单设施（``upsertBusinessEntityNode`` /
``linkBusinessRelation``），不自造 Neo4j 客户端。同步驱动调用统一走
``asyncio.to_thread``，不阻塞事件循环。
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

from app.domain.contract_clause_models import ContractClauseCandidate
from app.infrastructure import neo4j_client as neo4j

SOURCE_CONTRACT_CLAUSE = "contract_clause_candidate"


@dataclass(frozen=True, slots=True)
class ClauseGraphPayload:
    """入图所需的最小不可变快照（跨线程传递安全，不触碰 ORM 对象）。"""

    documentId: str
    documentName: str | None
    key: str
    title: str
    versionId: int
    pageNumber: int | None
    blockIds: list[Any]
    clauseType: str
    amount: str | None
    date: str | None
    counterparty: str | None
    evidenceHash: str


def clauseGraphKey(documentId: str, clauseNo: str | None, candidateId: int) -> str:
    """Clause 节点 key：同文档同条款重复发布 ⇒ 同 key（MERGE 幂等）。"""
    return f"{documentId}:{clauseNo or candidateId}"


def buildClauseGraphPayload(
    candidate: ContractClauseCandidate,
    *,
    documentId: str,
    documentName: str | None,
) -> ClauseGraphPayload:
    """把候选行转成不可变入图快照。"""
    return ClauseGraphPayload(
        documentId=documentId,
        documentName=documentName,
        key=clauseGraphKey(documentId, candidate.clause_no, candidate.id),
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


def _writeClauseGraph(payload: ClauseGraphPayload) -> None:
    """同步写入（供 ``asyncio.to_thread``）：Contract upsert → Clause MERGE → 边。"""
    neo4j.upsertBusinessEntityNode(
        label="Contract",
        key=payload.documentId,
        code=payload.documentId,
        name=payload.documentName,
        source="document_catalog",
    )
    neo4j.upsertBusinessEntityNode(
        label="Clause",
        key=payload.key,
        code=payload.key,
        name=payload.title,
        source=SOURCE_CONTRACT_CLAUSE,
        properties={
            "documentId": payload.documentId,
            "versionId": payload.versionId,
            "pageNumber": payload.pageNumber,
            "blockIds": payload.blockIds,
            "clauseType": payload.clauseType,
            "amount": payload.amount,
            "date": payload.date,
            "counterparty": payload.counterparty,
        },
    )
    neo4j.linkBusinessRelation(
        relType="HAS_CLAUSE",
        fromLabel="Contract",
        fromKey=payload.documentId,
        toLabel="Clause",
        toKey=payload.key,
        properties={
            "evidenceHash": payload.evidenceHash,
            "versionId": payload.versionId,
        },
    )


async def publishClauseToGraph(payload: ClauseGraphPayload) -> None:
    """异步入口：Neo4j 同步驱动放线程池执行。

    失败向上抛（不吞）——调用方据此保持 DB「未决策」状态（fail-closed：
    图写不进去，确认就不算成立）。
    """
    await asyncio.to_thread(_writeClauseGraph, payload)


async def removeClauseFromGraph(key: str) -> int:
    """删除单个 Clause 节点（DETACH DELETE 连带 HAS_CLAUSE 边），返回删除数。

    用于「图已写、DB commit 失败」的 best-effort 补偿：保证红线
    「只有 ACCEPTED 入图」不被半成功破坏。Contract 节点是文档级节点，
    **不在此回滚**（Task 6 的删文档清理负责）。
    """
    return await asyncio.to_thread(neo4j.deleteBusinessEntityNode, "Clause", key)
