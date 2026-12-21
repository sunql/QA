"""关联有效期**写入口**的真实 PostgreSQL + 完整 API 链路验收（V1.4 关系有效期缺口）。

覆盖：

1. **写入带有效期** ⇒ 落列 + 响应回显 + **留痕**（CREATE 审计）；
2. **写入不带有效期** ⇒ 两列皆空 = 恒有效（= 既有行为）且**零审计**现状不变；
3. **``valid_to < valid_from`` 被拒** ⇒ 422 且**不落库**（先校验后写入）；
4. **改写有效期 ⇒ 读侧判定随之变化**（ONT-04 依据状态：EXPIRED ↔ VERIFIED）
   —— 证明写入口喂到的是**读侧真正消费**的那两列；
5. **显式传 null ⇒ 清空窗口**（退回恒有效）；
6. **只改一端 ⇒ 按改后完整窗口校验**（拿另一端的现值）；
7. **候选关联不参与正式判断**（PENDING 候选挡住生效行；候选表**没有**窗口列）。

⚠️ 写入口是**加性**的：不带窗口的调用与 0225 之前**逐条一致**。
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.models import AuditLog, DocumentEntityRelation
from app.infrastructure import database as dbModule
from app.services import object_knowledge_service
from app.services.business_object_registry import businessObjectRegistry
from app.tests._testapp import buildTestApp
from app.tests.integration._v14_ont04_support import (
    BASE_PATH,
    FIXED_NOW,
    FIXED_TODAY,
    OBJECT_CODE,
    cleanupBusinessSchema,
    getPath,
    seedCandidate,
    seedOnt04World,
    seedPolicyDocument,
)

pytestmark = pytest.mark.asyncio

_REL_BASE = "/api/v1/documents/relations"
#: 知识对象类型（本体类）—— 不在业务对象注册表里 ⇒ DTO 校验不依赖注册表刷新。
_KNOWLEDGE_ENTITY_TYPE = "ONTOLOGY_CLASS"


@pytest.fixture(autouse=True)
async def _relWriteIsolation(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
):
    """固定时钟（关联窗口按**时刻**裁决）+ 每用例清掉 thbi 替身 schema。"""
    monkeypatch.setattr(object_knowledge_service, "_today", lambda: FIXED_TODAY)
    monkeypatch.setattr(object_knowledge_service, "_now", lambda: FIXED_NOW)
    yield
    await cleanupBusinessSchema(dbSession)


@pytest.fixture()
async def ontClient(
    client: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
):
    """打开 ENABLE_OBJECT_KNOWLEDGE 的真实应用客户端（同库同工厂）。"""
    monkeypatch.setenv("ENABLE_OBJECT_KNOWLEDGE", "true")
    getSettings.cache_clear()
    app = buildTestApp(dbModule.getSessionFactory())
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        yield ac
    getSettings.cache_clear()


@pytest.fixture()
async def world(ontClient: AsyncClient, dbSession: AsyncSession) -> Any:
    """ONT-04 业务世界（真实 PG 替身）+ 刷新业务对象注册表（新对象码入册）。"""
    seeded = await seedOnt04World(dbSession)
    businessObjectRegistry.invalidate()
    await businessObjectRegistry.warmUp(dbSession)
    return seeded


async def _createDocument(client: AsyncClient, documentId: str) -> None:
    resp = await client.post(
        "/api/v1/documents",
        json={
            "documentId": documentId,
            "documentName": f"制度 {documentId}",
            "documentType": "SOP",
        },
    )
    assert resp.status_code == 201, resp.text


async def _relationRow(dbSession: AsyncSession, documentId: str) -> Any:
    rows = (
        await dbSession.execute(
            select(DocumentEntityRelation).where(
                DocumentEntityRelation.document_id == documentId
            )
        )
    ).scalars().all()
    return rows[0] if rows else None


async def _relationAuditRows(
    dbSession: AsyncSession, relationId: int, action: str
) -> list[AuditLog]:
    return list(
        (
            await dbSession.execute(
                select(AuditLog).where(
                    AuditLog.entity_type == "document_entity_relation",
                    AuditLog.entity_id == relationId,
                    AuditLog.action == action,
                )
            )
        ).scalars().all()
    )


# ---------------------------------------------------------------------------
# 1) 写入带有效期
# ---------------------------------------------------------------------------


async def test_create_relation_with_window_persists_and_is_audited(
    ontClient: AsyncClient, dbSession: AsyncSession
) -> None:
    """带窗口建关联 ⇒ 落列 + 回显 + **留痕**（CREATE 审计含窗口）。"""
    await _createDocument(ontClient, "DOC-WIN-1")
    payload = {
        "documentId": "DOC-WIN-1",
        "entityType": _KNOWLEDGE_ENTITY_TYPE,
        "entityKey": "REL_WRITE_TEST",
        "relationType": "CONTRACT",
        "validFrom": "2026-01-01T00:00:00Z",
        "validTo": "2026-12-01T00:00:00Z",
    }
    resp = await ontClient.post(_REL_BASE, json=payload)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["validFrom"] is not None
    assert body["validTo"] is not None

    row = await _relationRow(dbSession, "DOC-WIN-1")
    assert row is not None
    assert row.valid_from is not None and row.valid_to is not None
    assert row.valid_from.year == 2026 and row.valid_from.month == 1
    assert row.valid_to.month == 12

    # 留痕：带窗口 ⇒ 写一条 CREATE 审计（含窗口快照）。
    audits = await _relationAuditRows(dbSession, int(row.id), "CREATE")
    assert len(audits) == 1, "带有效期窗口建关联必须留痕"
    after = audits[0].after_json or {}
    assert after.get("validFrom") is not None
    assert after.get("validTo") is not None


# ---------------------------------------------------------------------------
# 2) 写入不带有效期 ⇒ 恒有效（既有行为）+ 零审计现状不变
# ---------------------------------------------------------------------------


async def test_create_relation_without_window_is_unbounded(
    ontClient: AsyncClient, dbSession: AsyncSession
) -> None:
    """不带窗口 ⇒ 两列皆空 = 无期限约束 = 恒有效（= 0225 之前的语义）。"""
    await _createDocument(ontClient, "DOC-WIN-2")
    resp = await ontClient.post(
        _REL_BASE,
        json={
            "documentId": "DOC-WIN-2",
            "entityType": _KNOWLEDGE_ENTITY_TYPE,
            "entityKey": "REL_WRITE_TEST",
            "relationType": "CONTRACT",
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["validFrom"] is None
    assert body["validTo"] is None

    row = await _relationRow(dbSession, "DOC-WIN-2")
    assert row is not None
    assert row.valid_from is None
    assert row.valid_to is None

    # ⚠️ 普通关联创建**零审计**是 C02 固化的现状 ⇒ 本包不动它。
    assert await _relationAuditRows(dbSession, int(row.id), "CREATE") == []


# ---------------------------------------------------------------------------
# 3) 窗口不自洽 ⇒ 422 且不落库
# ---------------------------------------------------------------------------


async def test_create_relation_rejects_inverted_window(
    ontClient: AsyncClient, dbSession: AsyncSession
) -> None:
    """``validTo < validFrom`` ⇒ 422（先校验后写入）且**不落库**。"""
    await _createDocument(ontClient, "DOC-WIN-3")
    resp = await ontClient.post(
        _REL_BASE,
        json={
            "documentId": "DOC-WIN-3",
            "entityType": _KNOWLEDGE_ENTITY_TYPE,
            "entityKey": "REL_WRITE_TEST",
            "relationType": "CONTRACT",
            "validFrom": "2026-12-01T00:00:00Z",
            "validTo": "2026-01-01T00:00:00Z",
        },
    )
    assert resp.status_code == 422, resp.text
    assert "有效期" in resp.text
    assert await _relationRow(dbSession, "DOC-WIN-3") is None


# ---------------------------------------------------------------------------
# 4) 改写有效期 ⇒ 读侧判定随之变化（ONT-04 依据状态）
# ---------------------------------------------------------------------------


async def test_update_window_changes_read_side_basis_status(
    ontClient: AsyncClient, dbSession: AsyncSession, world: Any
) -> None:
    """写入口写入的窗口 ⇒ ONT-04 依据状态**按该窗口**判定；改写后判定随之变化。"""
    await seedPolicyDocument(dbSession, documentId="DOC-WIN-4")
    create = await ontClient.post(
        _REL_BASE,
        json={
            "documentId": "DOC-WIN-4",
            "entityType": OBJECT_CODE,
            "entityKey": "*",
            "relationType": "CONTRACT",
            "validFrom": (FIXED_NOW - timedelta(days=10)).isoformat(),
            "validTo": (FIXED_NOW - timedelta(seconds=1)).isoformat(),
        },
        headers=world.adminHeaders,
    )
    assert create.status_code == 201, create.text
    relationId = int(create.json()["id"])

    # 文档本身健康（ACTIVE + 已发布版本）⇒ 只有**关联窗口**能判出 EXPIRED。
    resp = await getPath(
        ontClient, f"{BASE_PATH}/{OBJECT_CODE}/knowledge", world.adminHeaders
    )
    assert resp.status_code == 200, resp.text
    byDoc = {item["documentKey"]: item for item in resp.json()["formal"]}
    assert byDoc["DOC-WIN-4"]["basisStatus"] == "EXPIRED"

    # 改写窗口 ⇒ 读侧判定随之变化（改前 EXPIRED → 改后 VERIFIED）。
    update = await ontClient.put(
        f"{_REL_BASE}/{relationId}",
        json={
            "validFrom": (FIXED_NOW - timedelta(days=1)).isoformat(),
            "validTo": (FIXED_NOW + timedelta(days=1)).isoformat(),
        },
        headers=world.adminHeaders,
    )
    assert update.status_code == 200, update.text

    resp2 = await getPath(
        ontClient, f"{BASE_PATH}/{OBJECT_CODE}/knowledge", world.adminHeaders
    )
    byDoc2 = {item["documentKey"]: item for item in resp2.json()["formal"]}
    assert byDoc2["DOC-WIN-4"]["basisStatus"] == "VERIFIED"

    # 窗口变更**留痕**：UPDATE 审计的 before / after 都带窗口。
    audits = await _relationAuditRows(dbSession, relationId, "UPDATE")
    assert len(audits) == 1
    before = audits[0].before_json or {}
    after = audits[0].after_json or {}
    assert before.get("validTo") != after.get("validTo")
    assert after.get("validTo") is not None


# ---------------------------------------------------------------------------
# 5) 显式传 null ⇒ 清空窗口（退回恒有效）
# ---------------------------------------------------------------------------


async def test_update_can_clear_window_back_to_unbounded(
    ontClient: AsyncClient, dbSession: AsyncSession
) -> None:
    """显式传 ``validFrom/validTo: null`` ⇒ 清空窗口（= 恒有效）。"""
    await _createDocument(ontClient, "DOC-WIN-5")
    create = await ontClient.post(
        _REL_BASE,
        json={
            "documentId": "DOC-WIN-5",
            "entityType": _KNOWLEDGE_ENTITY_TYPE,
            "entityKey": "REL_WRITE_TEST",
            "relationType": "CONTRACT",
            "validFrom": "2026-01-01T00:00:00Z",
            "validTo": "2026-12-01T00:00:00Z",
        },
    )
    assert create.status_code == 201, create.text
    relationId = int(create.json()["id"])

    resp = await ontClient.put(
        f"{_REL_BASE}/{relationId}", json={"validFrom": None, "validTo": None}
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["validFrom"] is None
    assert body["validTo"] is None

    row = await _relationRow(dbSession, "DOC-WIN-5")
    assert row is not None
    assert row.valid_from is None and row.valid_to is None


# ---------------------------------------------------------------------------
# 6) 只改一端 ⇒ 按**改后**完整窗口校验；不带窗口字段的更新不动窗口
# ---------------------------------------------------------------------------


async def test_update_validates_against_resulting_window(
    ontClient: AsyncClient, dbSession: AsyncSession
) -> None:
    """只改终点时用**起点现值**一起校验 ⇒ 终点早于起点 ⇒ 422 且窗口不变。"""
    await _createDocument(ontClient, "DOC-WIN-6")
    create = await ontClient.post(
        _REL_BASE,
        json={
            "documentId": "DOC-WIN-6",
            "entityType": _KNOWLEDGE_ENTITY_TYPE,
            "entityKey": "REL_WRITE_TEST",
            "relationType": "CONTRACT",
            "validFrom": "2026-06-01T00:00:00Z",
            "validTo": "2026-12-01T00:00:00Z",
        },
    )
    assert create.status_code == 201, create.text
    relationId = int(create.json()["id"])

    bad = await ontClient.put(
        f"{_REL_BASE}/{relationId}", json={"validTo": "2026-01-01T00:00:00Z"}
    )
    assert bad.status_code == 422, bad.text

    row = await _relationRow(dbSession, "DOC-WIN-6")
    assert row is not None
    assert row.valid_to is not None and row.valid_to.month == 12

    # 不带窗口字段的更新 ⇒ 窗口**不动**（既有字段语义不变）。
    other = await ontClient.put(
        f"{_REL_BASE}/{relationId}", json={"relationType": "SOP"}
    )
    assert other.status_code == 200, other.text
    row2 = await _relationRow(dbSession, "DOC-WIN-6")
    assert row2 is not None
    assert row2.valid_from is not None and row2.valid_to is not None
    assert row2.valid_to.month == 12


# ---------------------------------------------------------------------------
# 7) 候选关联不参与正式判断（既有语义保持）
# ---------------------------------------------------------------------------


async def test_pending_candidate_blocks_formal_judgement(
    ontClient: AsyncClient, dbSession: AsyncSession, world: Any
) -> None:
    """候选（未确认）不参与有效期裁决：PENDING 候选挡住生效行的正式判断。"""
    await seedPolicyDocument(dbSession, documentId="DOC-WIN-7")
    create = await ontClient.post(
        _REL_BASE,
        json={
            "documentId": "DOC-WIN-7",
            "entityType": OBJECT_CODE,
            "entityKey": "*",
            "relationType": "8D_REPORT",
            "validFrom": (FIXED_NOW - timedelta(days=1)).isoformat(),
            "validTo": (FIXED_NOW + timedelta(days=1)).isoformat(),
        },
        headers=world.adminHeaders,
    )
    assert create.status_code == 201, create.text

    # 未写候选前 ⇒ 生效行进正式依据（窗口有效 ⇒ VERIFIED）。
    resp = await getPath(
        ontClient, f"{BASE_PATH}/{OBJECT_CODE}/knowledge", world.adminHeaders
    )
    byDoc = {item["documentKey"]: item for item in resp.json()["formal"]}
    assert byDoc["DOC-WIN-7"]["basisStatus"] == "VERIFIED"

    # 同三元组来一条 PENDING 候选 ⇒ 生效行**不再**进正式依据（既有语义）。
    await seedCandidate(
        dbSession,
        documentId="DOC-WIN-7",
        entityType=OBJECT_CODE,
        entityKey="*",
        relationType="8D_REPORT",
        status="PENDING",
    )
    resp2 = await getPath(
        ontClient, f"{BASE_PATH}/{OBJECT_CODE}/knowledge", world.adminHeaders
    )
    body2 = resp2.json()
    assert "DOC-WIN-7" not in {
        item["documentKey"] for item in body2["formal"]
    }
    assert any(item["documentKey"] == "DOC-WIN-7" for item in body2["candidates"])

    # 候选表**没有**有效期列 ⇒ 候选永远不参与有效期裁决（结构上保证）。
    # ⚠️ async session 里不能直接 `inspect(dbSession.get_bind())`（同步 IO ⇒
    # MissingGreenlet）；`inspect(sync_session)` 在 async 栈下也不可靠 ⇒
    # 直接查 information_schema（纯异步、无版本差异）。
    result = await dbSession.execute(
        text(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = :tableName"
        ),
        {"tableName": "document_entity_relation_candidate"},
    )
    columns = {row[0] for row in result.fetchall()}
    assert "valid_from" not in columns
    assert "valid_to" not in columns
