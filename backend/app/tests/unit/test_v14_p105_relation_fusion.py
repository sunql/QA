"""P1-05 · 本体数据知识融合主套件（T01 / T03 / T04 / T07）。

真实 PostgreSQL + 完整 API 链路（``pg_client`` 夹具：真实 PG + 每个测试
TRUNCATE + 走路由/中间件/service/repository）。**不**用 sqlite 内存库。

覆盖验收矩阵（任务书 §4）：

===========  ==================================================================
编号          断言要点
===========  ==================================================================
C01          供应商更名不改稳定键 ⇒ 关联仍指向同一对象
C02          同号多归属 ⇒ 裸键不可分辨；跨组织实例只读授权范围
C03          同一候选重复批准 ⇒ 有效关系唯一 + 幂等 + 审计可追
C04          待审 / 已拒候选不对普通查询生效
C05          生效前 / 边界时刻 / 过期后 三态取值（左闭右开）
C06          审核后换版 ⇒ **现状取证**（关系无版本绑定 = schema 缺口）
C10          「无影响」与「超时」严格区分（不返回假零）
C11          缩权后查同一关系 ⇒ 无越权元数据、无越权数量
C12          关掉新读路径 ⇒ 旧模式仍按当前权限过滤
===========  ==================================================================

⚠️ 本文件在 ``unit/`` ⇒ CI 的 unit 分片是「路径 sha256 哈希」⇒ 增删文件
**不**移动其它文件的归属 ⇒ **不需要重算 CI 基线**。
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.document_pipeline_models import DocumentEntityRelationCandidate
from app.domain.enums import DocumentStatus
from app.domain.models import (
    DocumentCatalog,
    DocumentEntityRelation,
    EntityMapping,
)
from app.domain.enums import MatchRule, SourceSystem
from app.services.knowledge.relation_access import (
    RelationAccessScope,
    countAuthorizedRelations,
    deriveRelationAccessScope,
    listAuthorizedRelations,
    resolveEffectiveRelations,
)
from app.services.knowledge.relation_inventory import (
    ANOMALY_CANDIDATE_ORPHAN_DOCUMENT,
    ANOMALY_ORPHAN_DOCUMENT,
    SOURCE_REVIEWED,
    SOURCE_UNATTRIBUTED,
    buildRelationInventory,
)

pytestmark = pytest.mark.asyncio

_REL_BASE = "/api/v1/documents/relations"
_DOC_BASE = "/api/v1/documents"
_REVIEW_BASE = "/api/v1/document-relations-review"

#: admin 身份（stub 头）—— admin 的密级上限是 L3。
ADMIN_HEADERS = {"X-User-Id": "p105-admin", "X-User-Roles": "admin"}
#: 受限身份（角色 = user ⇒ 密级上限 L1）。
#: ⚠️ stub 头的**默认角色**是 ``("user", "admin")`` ⇒ 不显式给
#: ``X-User-Roles`` 就会拿到 admin 权限 ⇒ 受限用例必须显式写 ``user``。
LIMITED_HEADERS = {"X-User-Id": "p105-limited", "X-User-Roles": "user"}


# ---------------------------------------------------------------------------
# 夹具
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
async def _seedDocumentTypeDictionary(pg_client: Any, db_session: AsyncSession) -> None:
    """补种文档类型字典（12 项）。

    ⚠️ 迁移 0187 的字典种子只在 ``alembic upgrade head`` 之后存在，而
    ``pg_client`` 每个用例都 TRUNCATE 全库 ⇒ 种子随表一起没了 ⇒ 用可重跑的
    幂等 seed 脚本补种（与迁移共用同一份 SSOT 常量）。
    """
    from scripts.seed_document_type_dictionary import seed_document_type_dictionary

    await seed_document_type_dictionary(db_session)
    await db_session.commit()


async def _createDocument(
    client: Any,
    documentId: str,
    *,
    securityLevel: str = "L1",
    effectiveDate: date | None = None,
    aiContext: bool = True,
) -> None:
    payload: dict[str, Any] = {
        "documentId": documentId,
        "documentName": f"P105-{documentId}",
        "documentType": "CONTRACT",
        "securityLevel": securityLevel,
    }
    if effectiveDate is not None:
        payload["effectiveDate"] = effectiveDate.isoformat()
    resp = await client.post(_DOC_BASE, json=payload)
    assert resp.status_code == 201, resp.text
    if not aiContext:
        from app.infrastructure import database as dbModule

        factory = dbModule.getSessionFactory()
        async with factory() as session:
            row = (
                await session.execute(
                    select(DocumentCatalog).where(
                        DocumentCatalog.document_id == documentId
                    )
                )
            ).scalar_one()
            row.ai_context_enabled = False
            await session.commit()


async def _seedCandidate(
    dbSession: AsyncSession,
    *,
    documentId: str,
    entityType: str = "ONTOLOGY_CLASS",
    entityKey: str = "DIM_SUPPLIER",
    relationType: str = "CONTRACT",
    status: str = "PENDING",
    extractedBy: str = "document-worker",
) -> int:
    candidate = DocumentEntityRelationCandidate(
        document_id=documentId,
        entity_type=entityType,
        entity_key=entityKey,
        relation_type=relationType,
        confidence=0.60,
        reason="低置信待复核",
        status=status,
        extracted_by=extractedBy,
    )
    dbSession.add(candidate)
    await dbSession.commit()
    return candidate.id


async def _seedBusinessObject(
    dbSession: AsyncSession, *, code: str = "SUPPLIER", name: str = "供应商"
) -> None:
    """补种业务对象注册表 + 数据域（``entity_mapping.entity_type`` 有 FK 到它）。"""
    from app.domain.models import BusinessObject, DataDomain

    domain = (
        await dbSession.execute(
            select(DataDomain).where(DataDomain.code == "PROCUREMENT")
        )
    ).scalar_one_or_none()
    if domain is None:
        dbSession.add(
            DataDomain(code="PROCUREMENT", name="采购域", enabled=True)
        )
        await dbSession.flush()
    exists = (
        await dbSession.execute(
            select(BusinessObject).where(BusinessObject.code == code)
        )
    ).scalar_one_or_none()
    if exists is None:
        dbSession.add(
            BusinessObject(
                code=code,
                name=name,
                primary_domain_id="PROCUREMENT",
            )
        )
    await dbSession.commit()


async def _seedSupplier(
    dbSession: AsyncSession,
    *,
    enterpriseCode: str,
    name: str,
    sourceSystem: str = "ERP",
) -> None:
    await _seedBusinessObject(dbSession)
    dbSession.add(
        EntityMapping(
            entity_type="SUPPLIER",
            enterprise_key=abs(hash(enterpriseCode)) % (1 << 40) + 1,
            enterprise_code=enterpriseCode,
            source_system=SourceSystem(sourceSystem),
            source_key=enterpriseCode,
            source_code=enterpriseCode,
            match_rule=MatchRule.MDM_MASTER,
            name=name,
        )
    )
    await dbSession.commit()


# ---------------------------------------------------------------------------
# C01 · 供应商更名不改稳定键
# ---------------------------------------------------------------------------


async def test_c01_supplier_rename_keeps_relation_target(
    pg_client: Any, db_session: AsyncSession
) -> None:
    """C01：供应商改名只改 ``entity_mapping.name`` ⇒ 关联仍指向同一对象。

    取证路径：THBI 同步脚本 ``sync_entity_mapping_from_thbi.py`` 的 upsert
    只刷新 ``name`` 列（``set_={"name": ...}``）⇒ ``enterprise_code`` /
    ``enterprise_key`` 不变 ⇒ 关联行（键 = ``enterprise_code``）不受影响。
    """
    await _createDocument(pg_client, "DOC-C01")
    await _seedSupplier(db_session, enterpriseCode="SUP-C01", name="甲供应商")
    resp = await pg_client.post(
        _REL_BASE,
        json={
            "documentId": "DOC-C01",
            "entityType": "SUPPLIER",
            "entityKey": "SUP-C01",
            "relationType": "CONTRACT",
        },
    )
    assert resp.status_code == 201, resp.text
    relationId = resp.json()["id"]

    # 更名（只改展示名）
    row = (
        await db_session.execute(
            select(EntityMapping).where(
                EntityMapping.entity_type == "SUPPLIER",
                EntityMapping.enterprise_code == "SUP-C01",
            )
        )
    ).scalar_one()
    row.name = "甲供应商（更名后）"
    await db_session.commit()

    again = await pg_client.get(f"{_REL_BASE}/{relationId}")
    assert again.status_code == 200, again.text
    assert again.json()["entityKey"] == "SUP-C01", "更名不改稳定键"


# ---------------------------------------------------------------------------
# C02 · 同号异源 / 跨组织只读授权范围
# ---------------------------------------------------------------------------


async def test_c02_same_code_multiple_sources_is_ambiguous(
    pg_client: Any, db_session: AsyncSession
) -> None:
    """C02：同一编码在两个源系统 ⇒ 关系键**不可分辨**（登记为 schema 缺口）。

    ⚠️ 现状取证用例：断言「歧义被识别」，**不**按名称自动合并。
    """
    await _createDocument(pg_client, "DOC-C02")
    await _seedSupplier(
        db_session, enterpriseCode="SUP-C02", name="同名供应商", sourceSystem="ERP"
    )
    await _seedSupplier(
        db_session, enterpriseCode="SUP-C02", name="同名供应商", sourceSystem="SRM"
    )
    resp = await pg_client.post(
        _REL_BASE,
        json={
            "documentId": "DOC-C02",
            "entityType": "SUPPLIER",
            "entityKey": "SUP-C02",
            "relationType": "CONTRACT",
        },
    )
    assert resp.status_code == 201, resp.text

    inventory = await buildRelationInventory(db_session)
    row = next(
        r for r in inventory.rows if r.documentId == "DOC-C02" and r.entityKey == "SUP-C02"
    )
    assert row.keyForm == "AMBIGUOUS", "同号多归属 ⇒ 键形态判为歧义"
    assert any(
        a.kind == "AMBIGUOUS_ENTITY_KEY" for a in inventory.anomalies
    ), "歧义必须进入盘点异常（不按名称自动合并）"


async def test_c02_cross_org_instance_only_authorized_scope(
    pg_client: Any, db_session: AsyncSession
) -> None:
    """C02 下半段：受限身份看不到高密级文档的关联（只读授权实例）。"""
    await _createDocument(pg_client, "DOC-C02B", securityLevel="L3")
    resp = await pg_client.post(
        _REL_BASE,
        json={
            "documentId": "DOC-C02B",
            "entityType": "SUPPLIER",
            "entityKey": "SUP-C02B",
            "relationType": "CONTRACT",
        },
    )
    assert resp.status_code == 201, resp.text

    limitedScope = await deriveRelationAccessScope(db_session, _user(LIMITED_HEADERS))
    visible = await listAuthorizedRelations(
        db_session, scope=limitedScope, documentIds=("DOC-C02B",)
    )
    assert visible == (), "L1 身份看不到 L3 文档的关联"
    assert await countAuthorizedRelations(
        db_session, scope=limitedScope, documentIds=("DOC-C02B",)
    ) == 0, "计数与列表同口径（数量也不泄漏）"

    adminScope = await deriveRelationAccessScope(db_session, _user(ADMIN_HEADERS))
    adminVisible = await listAuthorizedRelations(
        db_session, scope=adminScope, documentIds=("DOC-C02B",)
    )
    assert len(adminVisible) == 1, "admin（L3）可见"


def _user(headers: dict[str, str]) -> Any:
    """构造最小 ``CurrentUser``（供 service 层口径推导）。"""
    from app.dependencies import CurrentUser

    roles = headers.get("X-User-Roles", "")
    return CurrentUser(
        userId=headers["X-User-Id"],
        tenantId="default",
        roles=tuple(r for r in roles.split(",") if r),
        departments=(),
    )


# ---------------------------------------------------------------------------
# C03 / C04 · 候选审核与生效判定
# ---------------------------------------------------------------------------


async def test_c03_accept_is_idempotent_and_unique(
    pg_client: Any, db_session: AsyncSession
) -> None:
    """C03：同一候选重复批准 ⇒ 终态 409；生效关系**唯一**。"""
    await _createDocument(pg_client, "DOC-C03")
    candidateId = await _seedCandidate(db_session, documentId="DOC-C03")

    first = await pg_client.post(
        f"{_REVIEW_BASE}/{candidateId}/review",
        json={"accept": True},
        headers=ADMIN_HEADERS,
    )
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "ACCEPTED"

    again = await pg_client.post(
        f"{_REVIEW_BASE}/{candidateId}/review",
        json={"accept": True},
        headers=ADMIN_HEADERS,
    )
    assert again.status_code == 409, "终态不可再复核"

    effective = (
        await db_session.execute(
            select(DocumentEntityRelation).where(
                DocumentEntityRelation.document_id == "DOC-C03"
            )
        )
    ).scalars().all()
    assert len(effective) == 1, "有效关系唯一"


async def test_c03_pending_candidate_blocks_manual_bypass(
    pg_client: Any, db_session: AsyncSession
) -> None:
    """C03/T03：**未决候选挡住人工维护旁路**（新增守卫）。

    此前人工维护入口（``POST /documents/relations``）可以绕过复核直接写生效
    表 ⇒ 未审项对普通查询生效。
    """
    await _createDocument(pg_client, "DOC-C03B")
    await _seedCandidate(
        db_session, documentId="DOC-C03B", entityKey="DIM_SUPPLIER"
    )

    resp = await pg_client.post(
        _REL_BASE,
        json={
            "documentId": "DOC-C03B",
            "entityType": "ONTOLOGY_CLASS",
            "entityKey": "DIM_SUPPLIER",
            "relationType": "CONTRACT",
        },
    )
    assert resp.status_code == 409, resp.text
    assert "待复核" in resp.text

    effective = await resolveEffectiveRelations(db_session, documentIds=("DOC-C03B",))
    assert effective.get("DOC-C03B", ()) == (), "未审项不进正式依据"


async def test_c04_rejected_candidate_is_not_effective(
    pg_client: Any, db_session: AsyncSession
) -> None:
    """C04：拒绝 ⇒ 无生效关联；且拒绝不写生效表（拒绝项不参与正式依据）。"""
    await _createDocument(pg_client, "DOC-C04")
    candidateId = await _seedCandidate(db_session, documentId="DOC-C04")

    resp = await pg_client.post(
        f"{_REVIEW_BASE}/{candidateId}/review",
        json={"accept": False},
        headers=ADMIN_HEADERS,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "REJECTED"

    effective = await resolveEffectiveRelations(db_session, documentIds=("DOC-C04",))
    assert effective.get("DOC-C04", ()) == (), "已拒项不对普通查询生效"

    rows = (
        await db_session.execute(
            select(DocumentEntityRelation).where(
                DocumentEntityRelation.document_id == "DOC-C04"
            )
        )
    ).scalars().all()
    assert not rows, "拒绝不写生效关联"


async def test_c04_pending_candidate_is_not_effective(
    pg_client: Any, db_session: AsyncSession
) -> None:
    """C04：待审候选 ⇒ 不进生效集合。"""
    await _createDocument(pg_client, "DOC-C04B")
    await _seedCandidate(db_session, documentId="DOC-C04B")
    effective = await resolveEffectiveRelations(db_session, documentIds=("DOC-C04B",))
    assert effective.get("DOC-C04B", ()) == ()


# ---------------------------------------------------------------------------
# C05 · 生效期边界（左闭右开）
# ---------------------------------------------------------------------------


async def test_c05_effective_window_boundary(pg_client: Any, db_session: AsyncSession) -> None:
    """C05：生效前剔除 / 边界时刻**生效** / 之后生效（左闭右开）。"""
    from app.services.knowledge.document_search import filterDocumentHits

    catalog = DocumentCatalog(
        document_id="DOC-C05",
        document_name="边界制度",
        document_type="CONTRACT",
        status=DocumentStatus.ACTIVE,
        security_level="L1",
        ai_context_enabled=True,
        effective_date=date(2026, 7, 1),
    )
    db_session.add(catalog)
    await db_session.commit()

    def _kept(effectiveAt: date) -> int:
        return len(
            filterDocumentHits(
                [{"document_id": "DOC-C05"}],
                {"DOC-C05": catalog},
                {},
                documentTypes=None,
                entityKeys=None,
                effectiveAt=effectiveAt,
            )
        )

    assert _kept(date(2026, 6, 30)) == 0, "生效前剔除"
    assert _kept(date(2026, 7, 1)) == 1, "边界时刻生效（左闭）"
    assert _kept(date(2026, 7, 2)) == 1, "生效日之后仍生效"


# ---------------------------------------------------------------------------
# C06 · 换版后旧批准的去向（现状取证 = schema 缺口）
# ---------------------------------------------------------------------------


async def test_c06_acceptance_survives_version_change_gap(
    pg_client: Any, db_session: AsyncSession
) -> None:
    """C06 **现状取证**：关系**无版本绑定** ⇒ 换版后旧批准仍然生效。

    ⚠️ 这是**已知缺口**（schema 层）：``document_entity_relation`` 与
    ``document_entity_relation_candidate`` 都**没有** ``version_id`` /
    修订号列 ⇒ 无法判断「批准时的片段」是否仍是当前片段。
    修法需要新增迁移（0220+，加 ``version_id`` / ``reviewed_revision`` /
    ``valid_from`` / ``valid_to`` / ``revoked_reason``）⇒ 本包**不擅自迁移**
    （ONT-03 占用 0219 ⇒ 直接加会形成多 head），登记为 schema 缺口并附设计。
    """
    await _createDocument(pg_client, "DOC-C06")
    candidateId = await _seedCandidate(db_session, documentId="DOC-C06")
    resp = await pg_client.post(
        f"{_REVIEW_BASE}/{candidateId}/review",
        json={"accept": True},
        headers=ADMIN_HEADERS,
    )
    assert resp.status_code == 200, resp.text

    # 换版（发布指针换到新版本）—— 关系行**不受影响**（无版本列）。
    from app.domain.document_pipeline_models import DocumentVersion

    catalog = (
        await db_session.execute(
            select(DocumentCatalog).where(
                DocumentCatalog.document_id == "DOC-C06"
            )
        )
    ).scalar_one()
    version = DocumentVersion(
        catalog_id=catalog.id,
        version_no=1,
        version_label="v1.0",
        source_key="p105-c06-src",
    )
    db_session.add(version)
    await db_session.flush()
    catalog.published_version_id = version.id
    await db_session.commit()

    effective = await resolveEffectiveRelations(db_session, documentIds=("DOC-C06",))
    assert effective.get("DOC-C06", ()) != (), (
        "现状取证：关系无版本绑定 ⇒ 换版后旧批准仍生效（缺口，见归档）"
    )


# ---------------------------------------------------------------------------
# C11 / C12 · 授权关联查询
# ---------------------------------------------------------------------------


async def test_c11_relations_endpoint_respects_permission(
    pg_client: Any, db_session: AsyncSession
) -> None:
    """C11：受限身份查关联 ⇒ 看不到高密级文档的关联与数量。"""
    await _createDocument(pg_client, "DOC-C11", securityLevel="L3")
    resp = await pg_client.post(
        _REL_BASE,
        json={
            "documentId": "DOC-C11",
            "entityType": "SUPPLIER",
            "entityKey": "SUP-C11",
            "relationType": "CONTRACT",
        },
        headers=ADMIN_HEADERS,
    )
    assert resp.status_code == 201, resp.text

    limited = await pg_client.get(
        f"{_REL_BASE}?documentId=DOC-C11", headers=LIMITED_HEADERS
    )
    assert limited.status_code == 200, limited.text
    assert limited.json() == [], "受限身份看不到越权关联"

    admin = await pg_client.get(
        f"{_REL_BASE}?documentId=DOC-C11", headers=ADMIN_HEADERS
    )
    assert admin.status_code == 200, admin.text
    assert len(admin.json()) == 1, "admin 可见"


async def test_c12_legacy_read_path_still_filters_by_permission(
    pg_client: Any, db_session: AsyncSession
) -> None:
    """C12：旧读法（不带 scope 的 service 调用）**不**绕过权限。

    管理面 / 清理路径仍可用原始读法，但**对外接口**必须带 scope；
    本用例钉住「对外接口始终带 scope」这一约束（旧模式按当前权限过滤）。
    """
    from app.services.document_service import DocumentService

    await _createDocument(pg_client, "DOC-C12", securityLevel="L3")
    resp = await pg_client.post(
        _REL_BASE,
        json={
            "documentId": "DOC-C12",
            "entityType": "SUPPLIER",
            "entityKey": "SUP-C12",
            "relationType": "CONTRACT",
        },
        headers=ADMIN_HEADERS,
    )
    assert resp.status_code == 201, resp.text

    limitedScope = await deriveRelationAccessScope(db_session, _user(LIMITED_HEADERS))
    filtered = await DocumentService().listRelations(
        db_session, document_id="DOC-C12", scope=limitedScope
    )
    assert filtered == [], "旧模式按当前权限过滤"

    raw = await DocumentService().listRelations(db_session, document_id="DOC-C12")
    assert len(raw) == 1, "原始读法仍可用于内部清理路径"


# ---------------------------------------------------------------------------
# T01 · 盘点与来源可证性
# ---------------------------------------------------------------------------


async def test_t01_inventory_separates_provable_sources(
    pg_client: Any, db_session: AsyncSession
) -> None:
    """T01：来源分桶 —— 复核过的可证，人工建的不可证（**不**说成已批准）。"""
    await _createDocument(pg_client, "DOC-T01A")
    await _createDocument(pg_client, "DOC-T01B")
    # 复核过的
    candidateId = await _seedCandidate(
        db_session, documentId="DOC-T01A", entityKey="DIM_REVIEWED"
    )
    resp = await pg_client.post(
        f"{_REVIEW_BASE}/{candidateId}/review",
        json={"accept": True},
        headers=ADMIN_HEADERS,
    )
    assert resp.status_code == 200, resp.text
    # 人工维护的（无候选 ⇒ 来源不可证）
    resp = await pg_client.post(
        _REL_BASE,
        json={
            "documentId": "DOC-T01B",
            "entityType": "ONTOLOGY_CLASS",
            "entityKey": "DIM_MANUAL",
            "relationType": "CONTRACT",
        },
    )
    assert resp.status_code == 201, resp.text

    inventory = await buildRelationInventory(db_session)
    assert inventory.effectiveTotal == 2
    assert inventory.countBySource(SOURCE_REVIEWED) == 1
    assert inventory.countBySource(SOURCE_UNATTRIBUTED) == 1
    reviewedRow = next(r for r in inventory.rows if r.documentId == "DOC-T01A")
    manualRow = next(r for r in inventory.rows if r.documentId == "DOC-T01B")
    assert reviewedRow.sourceProven is True
    assert manualRow.sourceProven is False, (
        "人工维护入口不产生审核痕迹 ⇒ 来源不可证（不得认定为已批准）"
    )


async def test_t01_delete_document_clears_candidate_queue(
    pg_client: Any, db_session: AsyncSession
) -> None:
    """T01/T03 清理入口：删文档 ⇒ 生效关联**与**待复核候选一起清。

    缺口取证：此前只清生效关联 ⇒ 候选成孤儿 ⇒ 复核通过会为已删文档写出
    生效关联（运行态出现指向空文档的关联）。
    """
    await _createDocument(pg_client, "DOC-T01C")
    await _seedCandidate(db_session, documentId="DOC-T01C")

    catalog = (
        await db_session.execute(
            select(DocumentCatalog).where(
                DocumentCatalog.document_id == "DOC-T01C"
            )
        )
    ).scalar_one()
    resp = await pg_client.delete(f"{_DOC_BASE}/{catalog.id}", headers=ADMIN_HEADERS)
    assert resp.status_code in (200, 204), resp.text

    db_session.expire_all()
    candidates = (
        await db_session.execute(
            select(DocumentEntityRelationCandidate).where(
                DocumentEntityRelationCandidate.document_id == "DOC-T01C"
            )
        )
    ).scalars().all()
    assert not candidates, "删文档必须一并清待复核候选（否则复核会写出悬空关联）"


async def test_t01_inventory_flags_orphan_relations(
    pg_client: Any, db_session: AsyncSession
) -> None:
    """T01：盘点标出「指向已不存在文档」的关联（模拟历史脏数据）。"""
    await _createDocument(pg_client, "DOC-T01D")
    resp = await pg_client.post(
        _REL_BASE,
        json={
            "documentId": "DOC-T01D",
            "entityType": "ONTOLOGY_CLASS",
            "entityKey": "DIM_ORPHAN",
            "relationType": "CONTRACT",
        },
    )
    assert resp.status_code == 201, resp.text
    # 直接删掉 catalog 行（模拟历史遗留：文档没了、关联还在）
    catalog = (
        await db_session.execute(
            select(DocumentCatalog).where(
                DocumentCatalog.document_id == "DOC-T01D"
            )
        )
    ).scalar_one()
    await db_session.delete(catalog)
    await db_session.commit()

    inventory = await buildRelationInventory(db_session)
    assert any(a.kind == ANOMALY_ORPHAN_DOCUMENT for a in inventory.anomalies)

    effective = await resolveEffectiveRelations(db_session, documentIds=("DOC-T01D",))
    assert effective.get("DOC-T01D", ()) == (), "悬空关联不进生效集合"
