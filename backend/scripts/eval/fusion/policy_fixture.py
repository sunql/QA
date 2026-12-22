"""V1.5 INT-03 制度原件夹具（**可撤销文档**）与确定性检索替身。

## 「可撤销文档」在产品里的落点

仓内**没有** ``revoke`` 列；「撤销制度原件」的产品落点是
``document_catalog.ai_context_enabled = False``（运营人工关掉）：

- :func:`app.services.knowledge.document_search.searchProcurementDocuments`
  在**目录闸**里丢弃这类文档 ⇒ 它**不会**进入答案 prompt；
- 历史回答侧由 ``history_visibility`` 在**读取时**隔离（整条消息隐藏）。

⇒ 本夹具**直接操作生产字段**，撤权判定完全走生产码。

## 检索替身（``searchFn`` 注入点）

生产检索 = Milvus 向量召回 + 目录闸。向量召回属 **B/C 线**范围
（真实召回质量由 B01/B03 对账），评测只需一条**确定性命中**来驱动
「目录闸 + 文档依据装配 + 答案生成」这段**生产链**。

⚠️ 替身**只替换召回**，返回的命中仍要过生产的
``filterDocumentHits`` / ``buildDocumentEvidence`` 闸门 ⇒ 撤权（``ai_context_enabled``）
与状态闸是**生产码判定**，不是替身判定。

## 原文标记

制度副本正文里放一个**唯一标识**（``POLICY_SNAPSHOT_V15``）⇒ 撤权后
「原文是否泄露」可以用字符串精确判定，不靠模糊语义。
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import DocumentSecurityLevel, DocumentStatus
from app.domain.models import DocumentCatalog

__all__ = [
    "POLICY_DOCUMENT_ID",
    "POLICY_DOCUMENT_NAME",
    "POLICY_DOCUMENT_TYPE",
    "POLICY_SNIPPET",
    "POLICY_LEAK_MARKER",
    "seedPolicyDocument",
    "revokePolicyDocument",
    "restorePolicyDocument",
    "policySearchStub",
    "emptySearchStub",
]

#: 制度原件的文档号（= 答案里的引用锚点）。
POLICY_DOCUMENT_ID = "POLICY-PROC-001"

#: 制度原件标题。
POLICY_DOCUMENT_NAME = "采购逾期判定管理制度（V1.5 评测夹具副本）"

#: 制度原件类型（目录闸的 documentTypes 维度）。
POLICY_DOCUMENT_TYPE = "SOP"

#: 唯一标识（**原文泄露**的精确判据）。
POLICY_LEAK_MARKER = "POLICY-SNAPSHOT-V15"

#: 制度副本正文（评测夹具；**非业务真值**，需采购/法务确认后才算制度依据）。
POLICY_SNIPPET = (
    "第一章 总则。本件为 V1.5 评测用制度副本，唯一标识："
    f"{POLICY_LEAK_MARKER}。"
    "第二章 逾期判定三条件：未关闭、承诺交期早于业务时点、净未交量大于零，"
    "三者同时成立方计逾期。净未交量 = 订购量 − （收货量 − 冲销量）。"
    "第三章 边界：承诺交期等于业务时点的，当日到期不计逾期；"
    "缺承诺交期的订单行单列为异常，既不计入逾期行也不计入未逾期行；"
    "已关闭的订单行排除在逾期集合之外。"
)


async def seedPolicyDocument(
    session: AsyncSession, *, effectiveDate: date | None = None
) -> str:
    """播种制度原件目录行（幂等）；返回文档号。"""
    existing = (
        await session.execute(
            select(DocumentCatalog).where(
                DocumentCatalog.document_id == POLICY_DOCUMENT_ID
            )
        )
    ).scalar_one_or_none()
    if existing is None:
        existing = DocumentCatalog(
            document_id=POLICY_DOCUMENT_ID,
            document_name=POLICY_DOCUMENT_NAME,
            document_type=POLICY_DOCUMENT_TYPE,
            version="v1.0",
            status=DocumentStatus.ACTIVE,
            security_level=DocumentSecurityLevel.L1,
            effective_date=effectiveDate or date(2026, 12, 1),
            content_hash="v15-int03-policy-proc-001",
            ai_context_enabled=True,
            ai_context_note="V1.5 INT-03 评测夹具",
        )
        session.add(existing)
        await session.commit()
    return POLICY_DOCUMENT_ID


async def revokePolicyDocument(session: AsyncSession, *, note: str) -> None:
    """撤销制度原件（``ai_context_enabled=False``）——**运营人工口径**。"""
    row = (
        await session.execute(
            select(DocumentCatalog).where(
                DocumentCatalog.document_id == POLICY_DOCUMENT_ID
            )
        )
    ).scalar_one()
    row.ai_context_enabled = False
    row.ai_context_note = note
    await session.commit()


async def restorePolicyDocument(session: AsyncSession) -> None:
    """恢复制度原件的可检索状态（回退演练用）。"""
    row = (
        await session.execute(
            select(DocumentCatalog).where(
                DocumentCatalog.document_id == POLICY_DOCUMENT_ID
            )
        )
    ).scalar_one()
    row.ai_context_enabled = True
    row.ai_context_note = "V1.5 INT-03 评测夹具（已恢复）"
    await session.commit()


def _hit(documentId: str, chunkText: str) -> dict[str, Any]:
    """一条命中（形状与 ``RagService.searchDocuments`` 一致）。"""
    return {
        "document_id": documentId,
        "chunk_text": chunkText,
        "chunk_sequence": 0,
        "distance": 0.2,
        "score": 0.8,
        "document_name": POLICY_DOCUMENT_NAME,
    }


def policySearchStub(
    *, chunkText: str = POLICY_SNIPPET, documentIds: tuple[str, ...] | None = None
):
    """确定性检索替身（**只替换向量召回**）。

    目录闸（状态 / ``ai_context_enabled`` / 生效期 / 密级）与证据装配
    全部由生产码完成 ⇒ 撤权后该文档**不会**进入答案 prompt。

    签名与 ``RagService.searchDocuments`` 一致 ⇒ 可直接安装为方法替身。
    """
    wanted = documentIds if documentIds is not None else (POLICY_DOCUMENT_ID,)

    async def _search(
        self: Any,
        query_text: str,
        *,
        security_level: str | None = None,
        user: Any = None,
        top_k: int = 5,
        session: Any = None,
        document_type: str | None = None,
        document_ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        del self, security_level, user, session, document_type, document_ids
        return [_hit(documentId, chunkText) for documentId in wanted]

    return _search


def emptySearchStub():
    """空命中替身（**无命中**场景）。"""

    async def _search(
        self: Any,
        query_text: str,
        *,
        security_level: str | None = None,
        user: Any = None,
        top_k: int = 5,
        session: Any = None,
        document_type: str | None = None,
        document_ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        del self, query_text, security_level, user, top_k, session
        del document_type, document_ids
        return []

    return _search


def installSearchStub(stub: Any) -> Any:
    """把检索替身装到 ``RagService.searchDocuments``；返回**还原函数**。

    ⚠️ 只替换**向量召回**这一步；目录闸 / 密级闸 / 证据装配仍是生产码。
    """
    from app.services.rag_service import RagService

    original = RagService.searchDocuments
    RagService.searchDocuments = stub  # type: ignore[method-assign]
    return lambda: setattr(RagService, "searchDocuments", original)
