"""V1.3 A01 · P1-02：**入口级**验收用例（A01.01 / A01.04）。

三个必答场景（任务书 A01.01：「给第四条才相关的文档、旧版高分命中和空授权各写一个
**入口级**失败用例」）：

| 场景 | 期望 | 现状（改造前） |
|---|---|---|
| **只命中第 4 条**相关文档 | 扩召后正确入选 | ❌ `topK=3` 写死 ⇒ 第 4 条**根本取不到** |
| **旧版高分命中** | 不得进入授权结果 | ✅（既有 P0-02 指针闸 + 目录状态闸） |
| **空授权**（点名了不可见对象） | 结果为空，**不许**回落成「不按对象过滤 = 全都给」 | ✅（批次 2 fail-closed 收窄） |

本文件在 ``unit/`` 下但**打真实 PostgreSQL**（`seedEngine` 夹具）⇒ 数据准备与
断言都落在真实行上；**向量召回是替身**（`RagService.searchDocuments` 打桩）
⇒ 验的是「入口接线 + 既有闸 + 扩召口径」，**不是**向量召回质量。

⚠️ 新建文件放 ``unit/``：integration 分片按排序下标 mod 4 轮转 ⇒ 新建 integration
文件会移动分片归属 ⇒ 假「净新增失败」（见仓内 R-P4-1 记录）。
"""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.enums import (
    DocEntityRelationType,
    DocumentSecurityLevel,
    DocumentStatus,
    DocumentType,
)
from app.domain.models import (
    DataDomain,
    DocumentCatalog,
    DocumentEntityRelation,
)
from app.models.rbac import Organization
from app.services.chat_document_context import buildDocumentContextResult
from app.services.knowledge import entry_adapter as adapter
from app.services.knowledge.unified_retrieval import (
    UnifiedRequest,
    UnifiedRetrievalService,
)

#: 组织 / 域 / 业务对象（可见范围的最小可跑种子）。
ORG_CODE = "ORG_A"
DOMAIN_CODE = "PROCUREMENT"
ENTITY_TYPE = "SUPPLIER"
ENTITY_KEY = "S001"

_USER = SimpleNamespace(
    userId="u1",
    username="alice",
    roles=("user",),
    departments=(ORG_CODE,),
)


async def _seedScope(
    session: AsyncSession,
    *,
    withPrimaryOrg: bool = True,
) -> None:
    """种子：组织 + **把采购域挂到该组织**（`resolveKnowledgeScope` 的输入）。

    ⚠️ 域与业务对象由 `unit/conftest.py` 的 warmUp 夹具**已经种好**
    （`seedDataDomains` / `seedBusinessObjects`）⇒ 本函数只补组织并把域的
    主组织指过去（域无主组织 ⇒ 非 admin **看不见** ⇒ fail-closed）。

    ``withPrimaryOrg=False`` ⇒ 域**无主组织**（`primary_org_id IS NULL`）
    ⇒ 域可见性**不可判定**（review HIGH-2 的场景）。
    """
    org = Organization(code=ORG_CODE, name="A 组织")
    session.add(org)
    await session.flush()
    domain = await session.get(DataDomain, DOMAIN_CODE)
    assert domain is not None, "采购域应由 warmUp 夹具种好"
    domain.primary_org_id = org.id if withPrimaryOrg else None
    domain.enabled = True
    await session.commit()


async def _seedDocuments(
    session: AsyncSession,
    *,
    expiredIds: tuple[str, ...] = (),
) -> None:
    """种子：4 份文档（只有第 4 份关联目标业务对象）+ 1 条关联关系。"""
    for index in range(1, 5):
        docId = f"DOC-{index}"
        session.add(
            DocumentCatalog(
                document_id=docId,
                document_name=f"制度文档{index}",
                document_type=DocumentType.SOP,
                version="v1.0",
                status=DocumentStatus.EXPIRED
                if docId in expiredIds
                else DocumentStatus.ACTIVE,
                security_level=DocumentSecurityLevel.L1,
                effective_date=date(2026, 1, 1),
                owner=None,
            )
        )
    session.add(
        DocumentEntityRelation(
            document_id="DOC-4",
            entity_type=ENTITY_TYPE,
            entity_key=ENTITY_KEY,
            relation_type=DocEntityRelationType.SOP,
        )
    )
    await session.commit()


def _patchVectorSearch(monkeypatch: pytest.MonkeyPatch, docIds: tuple[str, ...]) -> None:
    """向量召回替身：按 ``top_k`` 截断（**与真实检索同形**）。"""

    async def _search(
        self: Any,
        query_text: str,
        *,
        user: Any = None,
        session: Any = None,
        top_k: int = 5,
        **kwargs: Any,
    ) -> list[dict[str, Any]]:
        return [
            {
                "document_id": docId,
                "chunk_text": f"条款正文 {docId}",
                "chunk_sequence": 0,
                "distance": 0.2,
                "score": 0.8,
                "document_name": f"制度文档{docId}",
            }
            for docId in docIds[:top_k]
        ]

    from app.services.rag_service import RagService

    monkeypatch.setattr(RagService, "searchDocuments", _search)


# ---------------------------------------------------------------------------
# A01.01 场景一：只命中第 4 条 ⇒ 旧路径取不到，扩召后可达
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_legacyEntryMissesFourthRelatedDocument(
    seedEngine: tuple[async_sessionmaker, AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """**入口级失败用例（改造前的缺陷）**：旧路径 `topK=3` ⇒ 第 4 条取不到。"""
    factory, _engine = seedEngine
    async with factory() as session:
        await _seedScope(session)
        await _seedDocuments(session)
        _patchVectorSearch(monkeypatch, ("DOC-1", "DOC-2", "DOC-3", "DOC-4"))
        monkeypatch.delenv(adapter.ENTRY_FLAGS[adapter.ENTRY_CHAT], raising=False)
        monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")  # 答案阶段主开关（既有）

        result = await buildDocumentContextResult(
            session,
            _USER,
            "供应商交付延迟怎么算",
            topK=3,
            entityKeys=[f"{ENTITY_TYPE}:{ENTITY_KEY}"],
        )

    # ⚠️ 必须断言**确实检索过**（否则「主开关没开」也会得到 None ⇒ 假绿）
    assert result.retrieval is not None
    assert result.retrieval.path == adapter.PATH_LEGACY
    assert result.context is None, (
        "旧路径 topK=3 写死 ⇒ 只取到 DOC-1..3 ⇒ 与对象相关的 DOC-4 根本没进窗口"
    )


@pytest.mark.asyncio
async def test_unifiedEntryFindsFourthRelatedDocument(
    seedEngine: tuple[async_sessionmaker, AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """扩召（3 → 15）⇒ 第 4 条相关文档**正确入选**（C01）。"""
    factory, _engine = seedEngine
    async with factory() as session:
        await _seedScope(session)
        await _seedDocuments(session)
        _patchVectorSearch(monkeypatch, ("DOC-1", "DOC-2", "DOC-3", "DOC-4"))
        monkeypatch.setenv(adapter.ENTRY_FLAGS[adapter.ENTRY_CHAT], "1")
        monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")  # 答案阶段主开关（既有）

        result = await buildDocumentContextResult(
            session,
            _USER,
            "供应商交付延迟怎么算",
            topK=3,
            entityKeys=[f"{ENTITY_TYPE}:{ENTITY_KEY}"],
        )

    assert result.context is not None
    assert "DOC-4" in result.context
    assert result.retrieval is not None
    assert result.retrieval.path == adapter.PATH_UNIFIED
    assert result.retrieval.refs == ("DOC-4",)


# ---------------------------------------------------------------------------
# A01.01 场景二：旧版 / 过期文档不得进入授权结果（C02）
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_expiredDocumentIsNotInAuthorizedResult(
    seedEngine: tuple[async_sessionmaker, AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """过期目录行（既有闸）⇒ 不得进入授权结果（**扩召也不放行**）。"""
    factory, _engine = seedEngine
    async with factory() as session:
        await _seedScope(session)
        await _seedDocuments(session, expiredIds=("DOC-4",))
        _patchVectorSearch(monkeypatch, ("DOC-1", "DOC-2", "DOC-3", "DOC-4"))
        monkeypatch.setenv(adapter.ENTRY_FLAGS[adapter.ENTRY_CHAT], "1")
        monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")  # 答案阶段主开关（既有）

        result = await buildDocumentContextResult(
            session,
            _USER,
            "供应商交付延迟怎么算",
            topK=3,
            entityKeys=[f"{ENTITY_TYPE}:{ENTITY_KEY}"],
        )

    assert result.retrieval is not None
    assert result.retrieval.refs == ()
    assert result.context is None


# ---------------------------------------------------------------------------
# A01.01 场景三：空授权 ⇒ 结果为空（不许回落成「全都给」）（C03 / X02）
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_invisibleEntityKeysYieldEmptyNotEverything(
    seedEngine: tuple[async_sessionmaker, AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """点名了**不可见**业务对象 ⇒ 空结果（**不许**回落成不按对象过滤）。"""
    factory, _engine = seedEngine
    async with factory() as session:
        await _seedScope(session)
        await _seedDocuments(session)
        _patchVectorSearch(monkeypatch, ("DOC-1", "DOC-2", "DOC-3", "DOC-4"))
        monkeypatch.setenv(adapter.ENTRY_FLAGS[adapter.ENTRY_CHAT], "1")
        monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")  # 答案阶段主开关（既有）

        result = await buildDocumentContextResult(
            session,
            _USER,
            "供应商交付延迟怎么算",
            topK=3,
            entityKeys=["OTHER_ENTITY:X999"],
        )

    assert result.retrieval is not None
    assert result.retrieval.outcome == adapter.OUTCOME_EMPTY
    assert result.retrieval.refs == ()
    assert result.context is None


# ---------------------------------------------------------------------------
# A01.04：合并、版本与来源；扩召无进展停止
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_sameEvidenceFromTwoRoutesIsMergedKeepingVersionAndSource() -> None:
    """多路命中**同一条证据**（同版本同片段）⇒ 合并成一条，**来源集合保留**。"""
    from app.domain.knowledge_schemas import (
        KNOWLEDGE_SOURCE_LIVE,
        KnowledgeEvidenceRead,
    )
    from app.services.knowledge.permission import KnowledgeScope

    def _evidence(releaseVersion: str | None) -> KnowledgeEvidenceRead:
        return KnowledgeEvidenceRead(
            channel="RAG",
            kind="DOCUMENT",
            ref="DOC-1",
            title="制度",
            snippet="交付延迟按日 0.5% 计违约金",
            source=KNOWLEDGE_SOURCE_LIVE,
            release_version=releaseVersion,
        )

    async def _scopeResolver(session: Any, **kwargs: Any) -> KnowledgeScope:
        return KnowledgeScope(
            domain_codes=("PROCUREMENT",),
            org_codes=("ORG_A",),
            entity_types=("SUPPLIER",),
            max_security_level="L1",
            is_admin=False,
        )

    async def _documentRoute(
        request: UnifiedRequest, *, topK: int, session: Any = None, user: Any = None
    ) -> list[Any]:
        return [_evidence("2026.12.16-1")]

    async def _ontologyRoute(
        request: UnifiedRequest, *, topK: int, session: Any = None, user: Any = None
    ) -> list[Any]:
        return [_evidence("2026.12.16-1")]

    service = UnifiedRetrievalService(
        scopeResolver=_scopeResolver,
        documentRoute=_documentRoute,
        ontologyRoute=_ontologyRoute,
    )

    result = await service.retrieve(
        UnifiedRequest(question="交付违约金", topK=5), user=_USER
    )

    assert len(result.evidence) == 1
    assert set(result.evidence[0].channels) == {"document", "ontology"}
    # 版本与来源**保留**（不被合并吞掉）
    assert result.evidence[0].evidence.release_version == "2026.12.16-1"
    assert result.evidence[0].evidence.source == KNOWLEDGE_SOURCE_LIVE


@pytest.mark.asyncio
async def test_differentVersionsAreNotMerged() -> None:
    """**版本不同** ⇒ 各自保留（文档片段与本体语义结果不互相覆盖）。"""
    from app.domain.knowledge_schemas import (
        KNOWLEDGE_SOURCE_LIVE,
        KnowledgeEvidenceRead,
    )
    from app.services.knowledge.permission import KnowledgeScope

    async def _scopeResolver(session: Any, **kwargs: Any) -> KnowledgeScope:
        return KnowledgeScope(
            domain_codes=("PROCUREMENT",),
            org_codes=("ORG_A",),
            entity_types=("SUPPLIER",),
            max_security_level="L1",
            is_admin=False,
        )

    async def _documentRoute(
        request: UnifiedRequest, *, topK: int, session: Any = None, user: Any = None
    ) -> list[Any]:
        # 文档片段：直读治理表（source=LIVE，无发布版本）
        return [
            KnowledgeEvidenceRead(
                channel="RAG",
                kind="DOCUMENT",
                ref="DOC-1",
                title="制度",
                snippet="交付延迟按日 0.5% 计违约金",
                source=KNOWLEDGE_SOURCE_LIVE,
            )
        ]

    async def _ontologyRoute(
        request: UnifiedRequest, *, topK: int, session: Any = None, user: Any = None
    ) -> list[Any]:
        # 本体语义结果：出自某一版发布（带版本）
        return [
            KnowledgeEvidenceRead(
                channel="RAG",
                kind="DOCUMENT",
                ref="DOC-1",
                title="制度",
                snippet="交付延迟按日 0.5% 计违约金",
                release_id=7,
                release_version="2026.12.16-1",
            )
        ]

    service = UnifiedRetrievalService(
        scopeResolver=_scopeResolver,
        documentRoute=_documentRoute,
        ontologyRoute=_ontologyRoute,
    )

    result = await service.retrieve(
        UnifiedRequest(question="交付违约金", topK=5), user=_USER
    )

    assert len(result.evidence) == 2
    versions = {item.evidence.release_version for item in result.evidence}
    assert versions == {None, "2026.12.16-1"}


@pytest.mark.asyncio
async def test_expansionStopsWhenNoProgress() -> None:
    """候选重复 ⇒ **无进展停止**并标明不完整（X01）。"""
    from app.domain.knowledge_schemas import KnowledgeEvidenceRead
    from app.services.knowledge.permission import KnowledgeScope

    calls: list[int] = []

    async def _scopeResolver(session: Any, **kwargs: Any) -> KnowledgeScope:
        return KnowledgeScope(
            domain_codes=("PROCUREMENT",),
            org_codes=("ORG_A",),
            entity_types=("SUPPLIER",),
            max_security_level="L1",
            is_admin=False,
        )

    async def _stuckRoute(
        request: UnifiedRequest, *, topK: int, session: Any = None, user: Any = None
    ) -> list[Any]:
        """永远返回**同一条**候选（但把窗口填满 ⇒ 看起来还有更多）。"""
        calls.append(topK)
        return [
            KnowledgeEvidenceRead(
                channel="RAG",
                kind="DOCUMENT",
                ref="DOC-1",
                title="制度",
                snippet="同一条内容",
            )
            for _ in range(topK)
        ]

    service = UnifiedRetrievalService(
        scopeResolver=_scopeResolver,
        documentRoute=_stuckRoute,
        ontologyRoute=_stuckRoute,
        routes=("document",),
    )

    result = await service.retrieve(
        UnifiedRequest(question="交付违约金", topK=3, budget=30), user=_USER
    )

    assert result.noProgress is True
    assert result.incomplete is True
    assert result.incompleteReason and "无进展" in result.incompleteReason
    # 停止而不是无限翻页
    assert len(calls) <= 3


# ---------------------------------------------------------------------------
# A01.03：Agent 工具的合同类型限制与身份 fail-closed（在统一路径下同样成立）
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_contractToolKeepsTypeRestrictionUnderUnifiedPath(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """统一路径下，合同检索**仍然只查 CONTRACT**（类型限制不许被统一编排吃掉）。"""
    from app.services import agent_tools_procurement as mod

    captured: dict[str, Any] = {}

    async def _fakeSearch(session: Any, user: Any, **kwargs: Any) -> list[Any]:
        captured.update(kwargs)
        return []

    monkeypatch.setattr(mod, "searchProcurementDocuments", _fakeSearch)
    monkeypatch.setenv(adapter.ENTRY_FLAGS[adapter.ENTRY_AGENT], "1")
    monkeypatch.setattr(
        "app.services.knowledge.permission.resolveKnowledgeScope",
        _fakeScopeResolver,
    )

    await mod.contractDocumentSearchHandler(
        None,
        {"question": "合同里的交付违约金怎么算", "topK": 3},
        SimpleNamespace(user=SimpleNamespace(userId="u1", roles=("user",), departments=(ORG_CODE,))),
    )

    assert captured["documentTypes"] == ["CONTRACT"]
    # 取数窗口 = 交付上限 × 扩召倍数（3 → 15）；**交付上限**仍是 3（见下面）
    assert captured["topK"] == 3 * 5


async def _fakeScopeResolver(session: Any, **kwargs: Any) -> Any:
    from app.services.knowledge.permission import KnowledgeScope

    return KnowledgeScope(
        domain_codes=("PROCUREMENT",),
        org_codes=(ORG_CODE,),
        entity_types=(ENTITY_TYPE,),
        max_security_level="L1",
        is_admin=False,
    )


# ---------------------------------------------------------------------------
# 回退演练（任务书 §6）：逐入口关闭新适配 ⇒ 复验旧路径的同一主体与权限
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_rollbackDrillKeepsSubjectAndPermissionOutcome(
    seedEngine: tuple[async_sessionmaker, AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """**逐入口关掉旁路** ⇒ 同一主体、同一权限口径下旧路径行为可复现。

    判据：
    - 旁路**开**：走统一编排；
    - 旁路**关**：回到旧路径（`path == legacy`），**权限结果不变**
      （点名了不可见对象 ⇒ 两条路径都为空 ⇒ 不许「回退 = 放权」）。
    """
    factory, _engine = seedEngine
    async with factory() as session:
        await _seedScope(session)
        await _seedDocuments(session)
        _patchVectorSearch(monkeypatch, ("DOC-1", "DOC-2", "DOC-3", "DOC-4"))
        monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")

        monkeypatch.setenv(adapter.ENTRY_FLAGS[adapter.ENTRY_CHAT], "1")
        unified = await buildDocumentContextResult(
            session,
            _USER,
            "供应商交付延迟怎么算",
            topK=3,
            entityKeys=["OTHER_ENTITY:X999"],
        )
        assert unified.retrieval is not None
        assert unified.retrieval.path == adapter.PATH_UNIFIED

        # 回退：关掉旁路 ⇒ 旧路径
        monkeypatch.setenv(adapter.ENTRY_FLAGS[adapter.ENTRY_CHAT], "0")
        legacy = await buildDocumentContextResult(
            session,
            _USER,
            "供应商交付延迟怎么算",
            topK=3,
            entityKeys=["OTHER_ENTITY:X999"],
        )
        assert legacy.retrieval is not None
        assert legacy.retrieval.path == adapter.PATH_LEGACY
        # 权限结果一致：**都没有**放行不可见对象的知识
        assert legacy.retrieval.refs == ()
        assert unified.retrieval.refs == ()


# ---------------------------------------------------------------------------
# HIGH-2：域可见性**不可判定**（primary_org_id IS NULL）⇒ 不得返空
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_domainWithoutPrimaryOrgDoesNotReturnEmpty(
    seedEngine: tuple[async_sessionmaker, AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """域**无主组织** ⇒ 域可见性不可判定 ⇒ 统一路径**不得**对用户返空。

    ⚠️ review HIGH-2：域闸只作用于**本体路**；文档路按既有**文档级密级闸**放行
    （与旧路径同口径）⇒ 普通用户（非域主组织成员）不会因为开闸就整体失去文档检索。
    """
    factory, _engine = seedEngine
    async with factory() as session:
        await _seedScope(session, withPrimaryOrg=False)
        await _seedDocuments(session)
        _patchVectorSearch(monkeypatch, ("DOC-1", "DOC-2", "DOC-3", "DOC-4"))
        monkeypatch.setenv(adapter.ENTRY_FLAGS[adapter.ENTRY_CHAT], "1")
        monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")

        result = await buildDocumentContextResult(
            session,
            _USER,
            "供应商交付延迟怎么算",
            topK=3,
            entityKeys=[f"{ENTITY_TYPE}:{ENTITY_KEY}"],
        )

    assert result.retrieval is not None
    assert result.retrieval.refs == ("DOC-4",), "域闸不可判定 ⇒ 不得整体返空"
    # 域闸不可判定的事实必须**可观测**（记降级，不误报成「无命中」）
    assert result.retrieval.outcome == adapter.OUTCOME_DEGRADED


# ---------------------------------------------------------------------------
# M2：冲突（C06）必须透出到注入块与工具输出
# ---------------------------------------------------------------------------


def _conflictFixture() -> Any:
    from app.domain.knowledge_schemas import KnowledgeConflictRead

    return KnowledgeConflictRead(
        key="DOCUMENT:DOC-1",
        reason="同一对象在多个通道给出不同内容",
        channels=("GRAPH", "RAG"),
        entries=(),
    )


@pytest.mark.asyncio
async def test_chatContextSurfacesConflicts(monkeypatch: pytest.MonkeyPatch) -> None:
    """冲突必须在**注入块**里显式写明「请人工核对」（否则会被静默吞掉）。"""
    from app.services import chat_document_context as chatDoc

    monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")
    conflict = _conflictFixture()

    async def _fakeRetrieve(session: Any, user: Any, **kwargs: Any) -> Any:
        from app.domain.knowledge_schemas import KnowledgeEvidenceRead

        return adapter.EntryRetrieval(
            path=adapter.PATH_UNIFIED,
            outcome=adapter.OUTCOME_OK,
            evidence=(
                KnowledgeEvidenceRead(
                    channel="RAG",
                    kind="DOCUMENT",
                    ref="DOC-1",
                    title="制度",
                    snippet="交付延迟按日 0.5% 计违约金",
                ),
            ),
            conflicts=(conflict,),
        )

    monkeypatch.setattr(chatDoc, "retrieveEntryEvidence", _fakeRetrieve)

    result = await chatDoc.buildDocumentContextResult(None, _USER, "交付违约金怎么算")

    assert result.context is not None
    assert "口径冲突" in result.context
    assert "人工核对" in result.context
    assert result.retrieval is not None
    assert len(result.retrieval.conflicts) == 1


@pytest.mark.asyncio
async def test_agentToolSurfacesConflicts(monkeypatch: pytest.MonkeyPatch) -> None:
    """冲突必须在**工具输出**里透出（C06 的「明确返回局限」）。"""
    from app.services import agent_tools_procurement as mod

    monkeypatch.setenv(adapter.ENTRY_FLAGS[adapter.ENTRY_AGENT], "1")
    conflict = _conflictFixture()

    from app.domain.knowledge_schemas import KnowledgeEvidenceRead

    evidence = KnowledgeEvidenceRead(
        channel="RAG",
        kind="DOCUMENT",
        ref="DOC-1",
        title="制度",
        snippet="交付延迟按日 0.5% 计违约金",
    )

    async def _fakeRetrieve(session: Any, user: Any, **kwargs: Any) -> Any:
        return adapter.EntryRetrieval(
            path=adapter.PATH_UNIFIED,
            outcome=adapter.OUTCOME_OK,
            evidence=(evidence,),
            conflicts=(conflict,),
        )

    monkeypatch.setattr(mod, "retrieveEntryEvidence", _fakeRetrieve)

    result = await mod.procurementPolicySearchHandler(
        None,
        {"question": "交付违约金怎么算"},
        SimpleNamespace(user=SimpleNamespace(userId="u1", roles=("user",), departments=(ORG_CODE,))),
    )

    assert result.data["conflicts"], "冲突必须出现在工具输出里"
    assert result.data["conflicts"][0]["key"] == "DOCUMENT:DOC-1"
    assert "人工核对" in result.answer
