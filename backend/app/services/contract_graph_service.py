"""合同条款证据入图编排（批 4a Task 5）。

设计（spec §证据节点模型）：

- **Clause 节点**：``key = {document_id}:v{version_id}:{clause_no or candidate.id}``
  （**含版本**：同文档同条款多版本 = 多节点，旧版本复核不得覆盖新版本锚点）；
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
import logging
from dataclasses import dataclass
from typing import Any

from app.domain.contract_clause_models import ContractClauseCandidate
from app.infrastructure import neo4j_client as neo4j

logger = logging.getLogger(__name__)

SOURCE_CONTRACT_CLAUSE = "contract_clause_candidate"
MSG_GRAPH_COMPENSATION_FAILED = "条款图写入失败后补偿删除失败（key=%s）：%s"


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


@dataclass(frozen=True, slots=True)
class ClauseGraphWriteResult:
    """一次图写入的结果快照（补偿决策依据）。"""

    key: str
    #: 写入前节点是否已存在（True = 上次已成功发布；补偿绝不能删它）
    wasPreExisting: bool


def clauseGraphKey(
    documentId: str, versionId: int, clauseNo: str | None, candidateId: int
) -> str:
    """Clause 节点 key：``{document_id}:v{version_id}:{clause_no or candidate.id}``。

    带版本段（设计稿「同文档同条款多版本 = 多节点（版本区分）」）——
    否则新版本复核会把旧版本的证据节点覆盖成新锚点，旧版本事实被篡改。
    """
    return f"{documentId}:v{versionId}:{clauseNo or candidateId}"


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
        key=clauseGraphKey(
            documentId, candidate.version_id, candidate.clause_no, candidate.id
        ),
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


def _deleteClauseQuietly(key: str) -> None:
    """best-effort 删除 Clause（连边）；失败只 warning（原始异常继续抛）。"""
    try:
        neo4j.deleteBusinessEntityNode("Clause", key)
    except Exception as exc:  # noqa: BLE001 - 补偿边界：绝不覆盖原始写图异常
        logger.warning(MSG_GRAPH_COMPENSATION_FAILED, key, exc, exc_info=True)


def _writeClauseGraph(payload: ClauseGraphPayload) -> ClauseGraphWriteResult:
    """同步写入（供 ``asyncio.to_thread``）：探测 → Contract → Clause → 边。

    中途失败（Clause MERGE 之后）⇒ 若节点不是写前已存在的，best-effort 删除
    本次刚写的 Clause（连带 HAS_CLAUSE 边），避免「图里有未 ACCEPTED 的孤儿」。
    写前已存在（上次已成功发布）⇒ **绝不删除**。
    """
    wasPreExisting = neo4j.getBusinessEntityNode("Clause", payload.key) is not None
    clauseUpserted = False
    try:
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
        clauseUpserted = True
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
    except Exception:
        if clauseUpserted and not wasPreExisting:
            _deleteClauseQuietly(payload.key)
        raise
    return ClauseGraphWriteResult(key=payload.key, wasPreExisting=wasPreExisting)


async def publishClauseToGraph(payload: ClauseGraphPayload) -> ClauseGraphWriteResult:
    """异步入口：Neo4j 同步驱动放线程池执行。

    失败向上抛（不吞）——调用方据此保持 DB「未决策」状态（fail-closed：
    图写不进去，确认就不算成立）。成功返回写入快照（含 ``wasPreExisting``），
    供 commit 失败时决定是否补偿。
    """
    return await asyncio.to_thread(_writeClauseGraph, payload)


async def removeClauseFromGraph(key: str) -> int:
    """删除单个 Clause 节点（DETACH DELETE 连带 HAS_CLAUSE 边），返回删除数。

    用于「图已写、DB commit 失败」的 best-effort 补偿：保证红线
    「只有 ACCEPTED 入图」不被半成功破坏。Contract 节点是文档级节点，
    **不在此回滚**（Task 6 的删文档清理负责）。
    """
    return await asyncio.to_thread(neo4j.deleteBusinessEntityNode, "Clause", key)
