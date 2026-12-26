"""V1.5.2 C4 · ONT-08 增量测试的共用夹具（真实 PG + 完整 API 链路）。

只被 ``test_v152_ont08_modeling.py`` 与既有 ``test_v15_ont08_modeling.py`` 复用；
**不是**测试节点（不改变 CI 分片/基线节点清单）。
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.discovery_models import DiscoverySource, MetadataSnapshot
from app.domain.document_pipeline_models import DocumentVersion
from app.domain.models import (
    DataSource,
    DocumentCatalog,
    LlmConfig,
    OntologyClass,
)
from app.models.rbac import Role, User, UserRole

#: 建模端点前缀。
PREFIX = "/api/v1/ontology-modeling"

#: 管理员（命中种子用户 ⇒ admin 角色 + dbUserId）。
ADMIN = {"X-User-Id": "ont08-admin"}

#: 普通用户（不命中种子用户 ⇒ 默认普通角色；建模读/写均须 403）。
READER = {
    "X-User-Id": "ont08-reader",
    "X-User-Roles": "user",
    "X-User-Departments": "dept-a",
}


class FakeResponse:
    """模型回复替身（带计量字段 ⇒ 计量链可验）。"""

    def __init__(self, content: str) -> None:
        self.content = content
        self.modelName = "fake-model"
        self.promptTokens = 120
        self.completionTokens = 45
        self.totalTokens = 165
        self.cachedTokens = None


class FakeClient:
    """模型客户端替身：replies 里每一项是字符串或异常（异常 ⇒ 抛）。"""

    def __init__(self, replies: list[Any]) -> None:
        self._replies = list(replies)
        self.calls: list[list[Any]] = []

    async def complete(self, messages: list[Any], **_: Any) -> FakeResponse:
        self.calls.append(list(messages))
        if not self._replies:
            return FakeResponse("{}")
        content = self._replies.pop(0) if len(self._replies) > 1 else self._replies[0]
        if isinstance(content, BaseException):
            raise content
        return FakeResponse(str(content))


def installFakeModel(
    monkeypatch: Any, replies: list[Any]
) -> FakeClient:
    """把建模服务换成**假模型**（只换工厂 ⇒ 生产链路照走）。"""
    from app.api.v1 import ontology_modeling as apiModule
    from app.services.ontology_modeling.modeling_service import (
        OntologyModelingService,
    )

    fake = FakeClient(replies)
    monkeypatch.setattr(
        apiModule,
        "_modelingService",
        OntologyModelingService(llmFactory=lambda _config: fake),
    )
    return fake


def buildModelingApp() -> Any:
    """建建模/草稿开关**打开**的测试 app。"""
    from app.infrastructure import database as dbModule
    from app.tests._testapp import buildTestApp

    return buildTestApp(dbModule.getSessionFactory())


def defaultTables() -> list[dict[str, Any]]:
    """默认快照（采购订单表 + 主外键）。"""
    return [
        {
            "tableName": "T_PO",
            "primaryKeys": ["PO_NO"],
            "foreignKeys": [
                {"columnName": "SUPPLIER_CODE", "refTable": "T_SUPPLIER"}
            ],
            "columns": [
                {"columnName": "PO_NO", "dataType": "VARCHAR"},
                {"columnName": "SUPPLIER_CODE", "dataType": "VARCHAR"},
            ],
        }
    ]


async def seedModelingData(
    session: AsyncSession,
    *,
    tables: list[dict[str, Any]] | None = None,
    withModel: bool = True,
    adminUsername: str = "ont08-admin",
) -> dict[str, int]:
    """种：管理员 + 数据源 + 发现源 + 元数据快照（+ 模型配置）。"""
    role = (
        await session.execute(select(Role).where(Role.code == "admin"))
    ).scalar_one_or_none()
    if role is None:
        role = Role(code="admin", name="admin")
        session.add(role)
        await session.flush()
    user = User(username=adminUsername, display_name=adminUsername)
    session.add(user)
    await session.flush()
    session.add(UserRole(user_id=user.id, role_id=role.id))

    datasource = DataSource(
        name="ONT-08 演示源",
        type="oracle",
        host="127.0.0.1",
        port=1521,
        database_name="demo",
        username="demo",
        password_encrypted="x",
        is_active=True,
        is_default=False,
    )
    session.add(datasource)
    await session.flush()

    source = DiscoverySource(
        name="ONT-08 源",
        datasource_id=datasource.id,
        owner="data-owner",
        access_policy={"mode": "READ_ONLY"},
    )
    session.add(source)
    await session.flush()

    snapshotTables = tables if tables is not None else defaultTables()
    snapshot = MetadataSnapshot(
        source_id=source.id,
        schema_hash=hashlib.sha256(b"ont08-v152").hexdigest(),
        snapshot_json={"schemaVersion": "v2", "tables": snapshotTables},
        table_count=len(snapshotTables),
        column_count=sum(len(t.get("columns") or []) for t in snapshotTables),
    )
    session.add(snapshot)

    if withModel:
        session.add(
            LlmConfig(
                model_name="fake-model",
                provider="openai",
                api_endpoint="http://127.0.0.1:1/v1",
                api_key_encrypted="x",
                cost_per_1k_input=0.001,
                cost_per_1k_output=0.002,
                is_active=True,
                capability_type="chat",
            )
        )
    await session.commit()
    await session.refresh(user)
    return {
        "userId": user.id,
        "sourceId": source.id,
        "datasourceId": datasource.id,
    }


async def seedDocument(
    session: AsyncSession,
    documentId: str,
    *,
    status: str = "ACTIVE",
    securityLevel: str = "L1",
    aiContextEnabled: bool = True,
    version: str = "v1.0",
) -> DocumentCatalog:
    """种一份文档目录（+ 一个已发布版本行）。"""
    catalog = DocumentCatalog(
        document_id=documentId,
        document_name=f"文档 {documentId}",
        document_type="POLICY",
        version=version,
        status=status,
        security_level=securityLevel,
        ai_context_enabled=aiContextEnabled,
    )
    session.add(catalog)
    await session.flush()
    session.add(
        DocumentVersion(
            catalog_id=catalog.id,
            version_no=1,
            version_label=version,
            source_key=f"{documentId}/{version}",
            status="PUBLISHED",
        )
    )
    await session.commit()
    await session.refresh(catalog)
    return catalog


async def seedLiveClass(session: AsyncSession, name: str) -> OntologyClass:
    """种一个**已生效**本体类（语义关系端点类）。"""
    row = OntologyClass(
        class_name=name,
        class_alias=name,
        source_table=name.upper(),
        object_type="Master",
        created_by="ont08-admin",
        version=1,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row


def candidateJson(
    *,
    candidateType: str = "OBJECT",
    targetKey: str = "class:PurOrder",
    payload: dict[str, Any] | None = None,
    reason: str = "T_PO 是采购订单主表",
    sourceRefs: list[dict[str, Any]] | None = None,
    conflicts: list[dict[str, Any]] | None = None,
    similarObjects: list[dict[str, Any]] | None = None,
    confidence: float = 0.8,
) -> str:
    """造一条模型回复里的候选（JSON 字符串）。"""
    body = {
        "candidateType": candidateType,
        "targetKey": targetKey,
        "payload": payload if payload is not None else {"className": "PurOrder"},
        "reason": reason,
        "sourceRefs": (
            sourceRefs
            if sourceRefs is not None
            else [{"kind": "table", "tableName": "T_PO"}]
        ),
        "conflicts": conflicts or [],
        "similarObjects": similarObjects or [],
        "confidence": confidence,
    }
    return json.dumps({"candidates": [body]}, ensure_ascii=False)


async def runOnce(
    client: Any,
    sourceId: int,
    *,
    headers: dict[str, str] | None = None,
    **extra: Any,
) -> Any:
    response = await client.post(
        f"{PREFIX}/runs",
        json={"source_id": sourceId, **extra},
        headers=headers or ADMIN,
    )
    assert response.status_code == 201, response.text
    return response.json()


__all__ = [
    "ADMIN",
    "PREFIX",
    "READER",
    "FakeClient",
    "FakeResponse",
    "buildModelingApp",
    "candidateJson",
    "defaultTables",
    "installFakeModel",
    "runOnce",
    "seedDocument",
    "seedLiveClass",
    "seedModelingData",
]
