"""A01 · V1.4：**角色边界**（跨组织同名对象在检索链上的隔离）。

## 这个文件回答什么

V1.4 总控把 **W1 优先项**定为「角色边界」：用 **D01 的角色快照**建夹具，
验证**跨组织同名对象**在检索链上是否隔离。

D01 的快照给的是**资产层**口径（两数据源 `THBI` / `THBI2` × 三档位）。
A01 要把它**接到检索链**上 ⇒ 本文件按层取证：

| 用例 | 层 | 断言 |
|---|---|---|
| `test_sameNamedObjectsHaveDifferentAssetKeys` | 资产层 | 跨组织同名的资产键**只差 `database` 段**（owner / name 完全相同）⇒ **裸名比对不足以隔离** |
| `test_crossOrgSubjectSeesNothingOnOtherDatasource` | 资产层 | A 的主体在 B 的数据源上**可见集合为空** ⇒ 隔离成立 |
| `test_businessDomainGateIsolatesByPrimaryOrg` | 域层 | 域按**主组织**隔离 ⇒ 点名别组织域里的对象 ⇒ **空结果**（不回落成「全都给」） |
| `test_recallLayerDropsDatabaseSegment` | 召回层 | `filterClassesByAssetKeys` 把 `database` 段**丢弃** ⇒ 纵深不足（**固化现状**，边界在执行层） |
| `test_executionLayerComparesWholeAssetKey` | 执行层 | 整串比较 ⇒ `database` 段**参与**判定 ⇒ 跨库同名不相等 |
| `test_documentLevelRevocationIsHonoredByAllEntries` | 文档层 | 「仅文档失权」样本（`ai_context_enabled=false`）⇒ **三个入口都不返回它** |
| `test_sameNamedDocumentsAreIndistinguishableInDocumentLayer` | 文档层 | **固化现状**：两份跨组织同名文档**都**返回 ⇒ 缺口登记给 D02 / D03 / C02 |

## ⚠️ 为什么「同名文档都返回」这条要**固化现状**而不是断言失败

仓内约定（`app/tests/integration/research/test_research_task.py`）：**不用 xfail**，
而是**固化现状让边界可见** ⇒ 哪天补上绑定，这条用例会**自己变红** ⇒ 提醒改档案。

⚠️ 本文件在 ``unit/`` 下但**打真实 PostgreSQL**（`seedEngine` 夹具）——
与 V1.3 A01 的既有文件同款（新建 integration 文件会移动 CI 分片归属）。
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.models import DataDomain
from app.services.knowledge import entry_adapter as adapter
from app.tests._v14_a01_support import (
    DATASOURCE_A,
    DATASOURCE_B,
    DOC_A,
    DOC_B,
    DOC_REVOKED,
    ORG_A,
    ORG_B,
    PROFILE_NONE,
    PROFILE_PARTIAL,
    SHARED_ENTITY_KEY,
    SHARED_ENTITY_TYPE,
    patchVectorRecall,
    resolveScope,
    seedBoundaryWorld,
)

#: 两个业务域：**主组织不同** ⇒ 域级隔离的锚点。
DOMAIN_A = "PROCUREMENT"
DOMAIN_B = "QUALITY"


def _currentUser(user: Any, *, roles: tuple[str, ...], departments: tuple[str, ...]) -> Any:
    """D01 的 `User` 行 ⇒ 入口侧身份（``roles`` / ``departments`` 服务端取）。"""
    from app.dependencies import CurrentUser

    return CurrentUser(
        userId=user.username,
        roles=roles,
        departments=departments,
        dbUserId=user.id,
    )


async def _seedDomains(session: AsyncSession, world: Any) -> None:
    """两个业务域：**主组织不同**（A 的域 / B 的域）⇒ 域级隔离的锚点。"""
    for code, org in ((DOMAIN_A, world.world.orgA), (DOMAIN_B, world.world.orgB)):
        domain = await session.get(DataDomain, code)
        if domain is None:
            domain = DataDomain(code=code, name=code)
            session.add(domain)
            await session.flush()
        domain.primary_org_id = org.id
        domain.enabled = True
    await session.commit()


# ---------------------------------------------------------------------------
# 资产层：跨组织同名的区分靠 database 段
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_sameNamedObjectsHaveDifferentAssetKeys(
    seedEngine: tuple[async_sessionmaker, AsyncSession],
) -> None:
    """跨组织同名对象 ⇒ 资产键**只差 `database` 段**（owner / name 完全相同）。"""
    factory, _engine = seedEngine
    async with factory() as session:
        world = await seedBoundaryWorld(session)
        userA = world.world.users[(PROFILE_PARTIAL, ORG_A)]
        userB = world.world.users[(PROFILE_PARTIAL, ORG_B)]

        scopeA = await resolveScope(
            session, datasource=world.world.datasourceA, user=userA, canMaintain=False
        )
        scopeB = await resolveScope(
            session, datasource=world.world.datasourceB, user=userB, canMaintain=False
        )

    keysA = set(scopeA.grantedAssetKeys)
    keysB = set(scopeB.grantedAssetKeys)
    assert keysA, "A 的主体在 A 的数据源上必须有授权"
    assert keysB, "B 的主体在 B 的数据源上必须有授权"

    # 两条授权键的**末两段**（owner / name）完全相同 ⇒ 只靠裸名比对**分不开**。
    def _ownerName(key: str) -> tuple[str, str]:
        parts = key.split(":")
        return (parts[-2], parts[-1])

    assert {_ownerName(k) for k in keysA} == {_ownerName(k) for k in keysB}
    # database 段不同 ⇒ 整串不同 ⇒ 隔离成立。
    assert keysA != keysB
    assert all(":THBI:" in k for k in keysA), "A 的授权键必须全部含 :THBI:"
    assert all(":THBI2:" in k for k in keysB), "B 的授权键必须全部含 :THBI2:"
    assert not any(":THBI2:" in k for k in keysA)
    assert not any(":THBI:" in k for k in keysB)


@pytest.mark.asyncio
async def test_crossOrgSubjectSeesNothingOnOtherDatasource(
    seedEngine: tuple[async_sessionmaker, AsyncSession],
) -> None:
    """**跨组织反证**：A 的主体在 B 的数据源上**可见集合为空**。"""
    factory, _engine = seedEngine
    async with factory() as session:
        world = await seedBoundaryWorld(session)
        userA = world.world.users[(PROFILE_PARTIAL, ORG_A)]

        scopeOnB = await resolveScope(
            session, datasource=world.world.datasourceB, user=userA, canMaintain=False
        )

    assert scopeOnB.visibleCodes == (), "A 的主体不得在 B 的数据源上看到任何对象"
    assert scopeOnB.queryableCodes == ()
    assert scopeOnB.grantedAssetKeys == frozenset()


# ---------------------------------------------------------------------------
# 域层：业务域按主组织隔离
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_businessDomainGateIsolatesByPrimaryOrg(
    seedEngine: tuple[async_sessionmaker, AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """域按**主组织**隔离 ⇒ 点名别组织域里的对象 ⇒ **空结果**。"""
    from app.services.chat_document_context import buildDocumentContextResult

    factory, _engine = seedEngine
    async with factory() as session:
        world = await seedBoundaryWorld(session)
        await _seedDomains(session, world)
        patchVectorRecall(monkeypatch, (DOC_A, DOC_B))
        monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")
        monkeypatch.setenv(adapter.ENTRY_FLAGS[adapter.ENTRY_CHAT], "1")

        user = _currentUser(
            world.world.users[(PROFILE_PARTIAL, ORG_A)],
            roles=("v14_buyer_a",),
            departments=(ORG_A,),
        )
        result = await buildDocumentContextResult(
            session,
            user,
            "质量异常怎么闭环",
            topK=3,
            # `NCR` 归属 QUALITY 域（主组织 = ORG_B）⇒ A 的主体**看不见**。
            entityKeys=["NCR:NCR-1"],
        )

    assert result.retrieval is not None
    assert result.retrieval.refs == (), "点名别组织域的对象 ⇒ 必须为空（不许回落成全都给）"
    assert result.retrieval.outcome == adapter.OUTCOME_EMPTY


# ---------------------------------------------------------------------------
# 召回层：database 段被丢弃（纵深不足，固化现状）
# ---------------------------------------------------------------------------


def test_recallLayerDropsDatabaseSegment() -> None:
    """**固化现状**：召回候选层把 `database` 段丢弃 ⇒ 比对退化为 `(owner, name)`。

    ⚠️ 这一层**不是安全边界**（函数 docstring 自述「仅召回层收窄」）⇒ 真正的
    边界在执行层（下一条用例）。本用例的价值：**让纵深不足可见**。
    """
    from app.services.recall_datasource_filter import filterClassesByAssetKeys

    class _FakeClass:
        def __init__(self, sourceTable: str) -> None:
            self.source_table = sourceTable

    # 两个数据源、**同名同 owner**、只有 database 段不同的两条授权键。
    keyB = "v1:UNKNOWN:THBI2:PURCHASE:PURCHASE_ORDER"
    kept, dropped = filterClassesByAssetKeys(
        [_FakeClass("PURCHASE.PURCHASE_ORDER")], frozenset({keyB})
    )

    assert kept, (
        "固化现状：召回层只看 (owner, name) ⇒ 另一 database 的同名授权也会放行"
        "（隔离实际由 datasource_id 作用域 + 执行层整串比较保证）"
    )
    assert dropped == []


def test_executionLayerComparesWholeAssetKey() -> None:
    """执行层按**整串**比较 ⇒ `database` 段参与判定 ⇒ 跨库同名**不相等**。"""
    from app.services.data_asset_key import (
        OBJECT_TYPE_UNKNOWN,
        AssetKey,
        canonicalAssetKey,
    )
    from app.services.data_permission_asset_service import EffectiveAssetAccess

    keyA = AssetKey(
        datasourceId=1,
        database="THBI",
        owner="PURCHASE",
        objectType=OBJECT_TYPE_UNKNOWN,
        name="PURCHASE_ORDER",
    )
    keyB = AssetKey(
        datasourceId=2,
        database="THBI2",
        owner="PURCHASE",
        objectType=OBJECT_TYPE_UNKNOWN,
        name="PURCHASE_ORDER",
    )
    access = EffectiveAssetAccess(
        user_id=1,
        datasource_id=1,
        fullAccess=False,
        assets=frozenset({canonicalAssetKey(keyA)}),
    )

    assert access.allowsAsset(keyA) is True
    assert access.allowsAsset(keyB) is False, (
        "跨 database 的同名对象在执行层**必须**不相等（整串比较）"
    )


# ---------------------------------------------------------------------------
# 文档层：失权样本 + 同名歧义（缺口）
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_documentLevelRevocationIsHonoredByAllEntries(
    seedEngine: tuple[async_sessionmaker, AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """「**仅文档失权**」样本 ⇒ **三个入口都不返回它**（A01.04 → D07 可回放样本）。"""
    from fastapi import Response

    from app.api.v1 import procurement_knowledge_documents as apiMod
    from app.services import agent_tools_procurement as agentTools
    from app.services.chat_document_context import buildDocumentContextResult

    factory, _engine = seedEngine
    async with factory() as session:
        world = await seedBoundaryWorld(session)
        await _seedDomains(session, world)
        patchVectorRecall(monkeypatch, (DOC_A, DOC_B, DOC_REVOKED))
        monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")
        monkeypatch.setenv(adapter.ENTRY_FLAGS[adapter.ENTRY_CHAT], "1")
        monkeypatch.setenv(adapter.ENTRY_FLAGS[adapter.ENTRY_AGENT], "1")
        monkeypatch.setenv(adapter.ENTRY_FLAGS[adapter.ENTRY_API], "1")

        user = _currentUser(
            world.world.users[(PROFILE_PARTIAL, ORG_A)],
            roles=("v14_buyer_a",),
            departments=(ORG_A,),
        )
        entityKeys = [f"{SHARED_ENTITY_TYPE}:{SHARED_ENTITY_KEY}"]

        chatResult = await buildDocumentContextResult(
            session, user, "采购订单制度", topK=3, entityKeys=entityKeys
        )
        agentResult = await agentTools.procurementPolicySearchHandler(
            session,
            {"question": "采购订单制度", "limit": 3},
            type("Ctx", (), {"user": user, "actor": user.userId})(),
        )
        body = apiMod.ProcurementDocumentSearchRequest(
            question="采购订单制度", entityKeys=entityKeys, topK=3
        )
        apiEvidence = await apiMod.searchProcurementKnowledgeDocuments(
            Response(), body, user, session
        )

    chatRefs = set(chatResult.retrieval.refs) if chatResult.retrieval else set()
    agentRefs = {str(item.get("ref")) for item in agentResult.data.get("evidence", [])}
    apiRefs = {str(item.ref) for item in apiEvidence}

    for name, refs in (
        ("Chat", chatRefs),
        ("Agent", agentRefs),
        ("API", apiRefs),
    ):
        assert DOC_REVOKED not in refs, f"{name} 入口返回了已失权的文档（文档层失权未生效）"
        assert DOC_A in refs, f"{name} 入口应当返回可见文档"


@pytest.mark.asyncio
async def test_sameNamedDocumentsAreIndistinguishableInDocumentLayer(
    seedEngine: tuple[async_sessionmaker, AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """**固化现状**：跨组织同名文档在文档层**不可分辨**（缺口）。

    ⚠️ 这是 V1.4 A01 **已确证的缺口**（不是本包引入的）：
    文档表**没有**组织 / 数据源维度；`document_entity_relation.entity_key`
    只到本体 / 业务对象语义键（无 `database` 段）⇒ 跨组织同名对象在文档检索层
    **必然**不可分辨。

    ⇒ 修复需要「文档 ↔ 数据源绑定」（**D02 / D03 / C02 的边界**）⇒ 本包只取证
    与登记，不越界改 schema。

    ⚠️ 本用例**固化现状**：哪天绑定补上，这条用例会变红 ⇒ 提醒同步改档案。
    """
    from app.services.chat_document_context import buildDocumentContextResult

    factory, _engine = seedEngine
    async with factory() as session:
        world = await seedBoundaryWorld(session)
        await _seedDomains(session, world)
        patchVectorRecall(monkeypatch, (DOC_A, DOC_B))
        monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")
        monkeypatch.setenv(adapter.ENTRY_FLAGS[adapter.ENTRY_CHAT], "1")

        user = _currentUser(
            world.world.users[(PROFILE_PARTIAL, ORG_A)],
            roles=("v14_buyer_a",),
            departments=(ORG_A,),
        )
        result = await buildDocumentContextResult(
            session,
            user,
            "采购订单制度",
            topK=3,
            entityKeys=[f"{SHARED_ENTITY_TYPE}:{SHARED_ENTITY_KEY}"],
        )

    refs = set(result.retrieval.refs) if result.retrieval else set()
    assert DOC_A in refs and DOC_B in refs, (
        "固化现状：文档层没有组织 / 数据源维度 ⇒ 跨组织同名文档都返回"
        "（缺口已登记给 D02 / D03 / C02）"
    )


# ---------------------------------------------------------------------------
# 空集假绿防护
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_noneProfileSubjectStillSeesDocumentsInDocumentLayer(
    seedEngine: tuple[async_sessionmaker, AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """**固化现状**：**零授权**主体在文档层仍能拿到文档（密级闸只看密级）。

    ⚠️ 这是「文档层无组织维度」的第二面：文档密级闸
    （`document_clearance.buildClearanceFilter`）只按**密级**放行，
    **完全不读** `user.departments` ⇒ 无权主体照样拿得到 L1 文档。
    ⇒ 与上一条同源，登记给 D02 / D03 / C02。
    """
    from app.services.chat_document_context import buildDocumentContextResult

    factory, _engine = seedEngine
    async with factory() as session:
        world = await seedBoundaryWorld(session)
        await _seedDomains(session, world)
        patchVectorRecall(monkeypatch, (DOC_A, DOC_B))
        monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")
        monkeypatch.setenv(adapter.ENTRY_FLAGS[adapter.ENTRY_CHAT], "1")

        user = _currentUser(
            world.world.users[(PROFILE_NONE, ORG_A)],
            roles=("v14_viewer_a",),
            departments=(),
        )
        result = await buildDocumentContextResult(
            session,
            user,
            "采购订单制度",
            topK=3,
            entityKeys=[f"{SHARED_ENTITY_TYPE}:{SHARED_ENTITY_KEY}"],
        )

    refs = set(result.retrieval.refs) if result.retrieval else set()
    assert DOC_A in refs and DOC_B in refs, (
        "固化现状：文档密级闸只按密级放行 ⇒ 零授权主体仍拿得到 L1 文档"
        "（缺口已登记给 D02 / D03 / C02）"
    )


def test_datasourceAliasesAreDistinct() -> None:
    """空集假绿防护：两个数据源别名必须不同（否则「跨源隔离」无意义）。"""
    assert DATASOURCE_A != DATASOURCE_B
    assert ORG_A != ORG_B
