"""V1.5.2 · INT-07.T02 —— 真实认证权限矩阵（只读 / 管理员 / 撤权 / A / A+B）。

## 为什么要有这个文件

INT-07 是全线「身份 / 权限契约提供方」（首日交身份）；任务书 §Δ / T02 要求
**用真实认证**建立授权矩阵，核对**文档写面**与**数据源维护权限**，并引用
#286（本体写面 admin-only）与 #290（文档删除 admin-only + 密级闸）的同版证据。

本文件用 **Bearer JWT（真实验签 + user_sessions + DB 角色解析）** 与真实
PostgreSQL，对矩阵的关键格做**行为面**断言：

| 身份 \\ 面 | 本体写面 (#286) | 表 ACL 开关 | 文档删除 (#290) | 数据源 CRUD | 数据范围 |
|---|---|---|---|---|---|
| 只读（role=user） | 403 | 403 | 403 | 201/200/204（现状 sentinel） | 仅授权资产 |
| 管理员（role=admin） | 201 | 204 | 204 + 审计 | 允许 | 旁路 |
| 撤权（admin 被移除角色） | 403 | 403 | 403（行仍在） | — | — |
| A / A+B | — | — | — | — | 只看 A / 看 A+B |
| 无有效身份（无效 Bearer） | 401/403 | — | 服务层无身份见 B6 用例 | — | — |

## 纪律

- 真实 PostgreSQL + 完整 API 链路 + 真实 Bearer；**不 mock 被测逻辑**。
- 相邻写面（文档 PUT / 数据源 CRUD）的**现状 sentinel** 用例：PASS = 现状被
  准确记录，**不是**行为已获批准；收紧策略后这些断言会红（刻意提醒同步归档）。
- 不新增/修改生产代码；**不给已有 admin 保护的语义激活接口叠加守卫**。
- 设 ``INT07_V152_EVIDENCE_DIR`` 时落盘实际请求/响应摘要（交下游与证据归档）。
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

pytestmark = pytest.mark.asyncio


def _matrixEvidence(name: str, payload: dict[str, Any]) -> None:
    """设了 ``INT07_V152_EVIDENCE_DIR`` 才落盘（与 D01/D05 证据约定一致）。"""
    outDir = os.environ.get("INT07_V152_EVIDENCE_DIR")
    if not outDir:
        return
    target = Path(outDir)
    target.mkdir(parents=True, exist_ok=True)
    (target / name).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )


async def _bearerIdentity(
    dbSession: AsyncSession, roleCode: str, *, tag: str
) -> tuple[Any, dict[str, str]]:
    """真实 DB 用户 + 真实 Bearer token（``Authorization: Bearer ...``）。"""
    from app.tests.integration._v14_p110_support import seedUserWithSession

    user, token = await seedUserWithSession(
        dbSession,
        username=f"v152-{tag}-{uuid4().hex[:8]}",
        roleCode=roleCode,
    )
    return user, {"Authorization": f"Bearer {token}"}


async def _revokeRoles(dbSession: AsyncSession, userId: int) -> None:
    """撤权：移除该用户的全部角色（同一 Bearer 会话仍有效）。"""
    from sqlalchemy import text

    await dbSession.execute(
        text("DELETE FROM user_roles WHERE user_id = :uid"), {"uid": userId}
    )
    await dbSession.commit()


async def _mintBearerForUser(
    dbSession: AsyncSession, user: Any
) -> dict[str, str]:
    """为既存真实 DB 用户签 Bearer（含 user_sessions 行）。"""
    from app.models.rbac import UserSession
    from app.services.jwt_codec import sign_jwt

    token, jti, exp = sign_jwt(user_id=user.id, username=user.username)
    dbSession.add(
        UserSession(
            jti=jti,
            user_id=user.id,
            issued_at=datetime.now(UTC),
            expires_at=exp,
        )
    )
    await dbSession.commit()
    return {"Authorization": f"Bearer {token}"}


async def test_permission_matrix_ontology_and_table_acl_real_bearer(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """只读 / 撤权 / 管理员 / 无有效身份 × 本体写面（#286）与表 ACL 开关。"""
    adminUser, adminHeaders = await _bearerIdentity(
        dbSession, "admin", tag="matrix-admin"
    )
    _readonlyUser, readonlyHeaders = await _bearerIdentity(
        dbSession, "user", tag="matrix-readonly"
    )
    revokedAdmin, revokedAdminHeaders = await _bearerIdentity(
        dbSession, "admin", tag="matrix-revoked"
    )
    await _revokeRoles(dbSession, revokedAdmin.id)

    suffix = uuid4().hex[:6]
    createdClasses: list[int] = []
    for className in (f"MATRIX_SRC_{suffix}", f"MATRIX_TGT_{suffix}"):
        resp = await client.post(
            "/api/v1/ontology/classes",
            json={"className": className, "sourceTable": "ZJTH.PRECEIPT"},
            headers=adminHeaders,
        )
        assert resp.status_code == 201, resp.text
        createdClasses.append(resp.json()["id"])
    joinPayload = {
        "sourceClassId": createdClasses[0],
        "sourceColumns": ["ID"],
        "targetClassId": createdClasses[1],
        "targetColumns": ["ID"],
    }
    readonlyJoin = await client.post(
        "/api/v1/ontology/joins", json=joinPayload, headers=readonlyHeaders
    )
    revokedJoin = await client.post(
        "/api/v1/ontology/joins", json=joinPayload, headers=revokedAdminHeaders
    )
    anonymousJoin = await client.post(
        "/api/v1/ontology/joins",
        json=joinPayload,
        headers={"Authorization": "Bearer not-a-jwt"},
    )
    adminJoin = await client.post(
        "/api/v1/ontology/joins", json=joinPayload, headers=adminHeaders
    )
    assert readonlyJoin.status_code == 403, readonlyJoin.text
    assert readonlyJoin.json()["detail"]["code"] == "PERMISSION_DENIED"
    assert revokedJoin.status_code == 403, revokedJoin.text
    assert anonymousJoin.status_code in (401, 403), anonymousJoin.text
    assert adminJoin.status_code == 201, adminJoin.text

    from app.domain.models import DataSource
    from app.infrastructure.security.crypto import encryptApiKey

    ds = DataSource(
        name=f"matrix-ds-{suffix}",
        type="postgresql",
        host="localhost",
        port=5432,
        database_name="qa_metadata_test",
        username="tester",
        password_encrypted=encryptApiKey("secret"),
        is_active=True,
        table_acl_enabled=False,
    )
    dbSession.add(ds)
    await dbSession.commit()
    await dbSession.refresh(ds)
    aclPath = f"/api/v1/datasources/{ds.id}/table-acl"
    readonlyAcl = await client.patch(
        aclPath, headers=readonlyHeaders, json={"enabled": True}
    )
    revokedAcl = await client.patch(
        aclPath, headers=revokedAdminHeaders, json={"enabled": True}
    )
    adminAcl = await client.patch(
        aclPath, headers=adminHeaders, json={"enabled": True}
    )
    assert readonlyAcl.status_code == 403, readonlyAcl.text
    assert revokedAcl.status_code == 403, revokedAcl.text
    assert adminAcl.status_code == 204, adminAcl.text

    _matrixEvidence(
        "matrix-ontology-acl.json",
        {
            "auth": "Bearer (real DB users + user_sessions)",
            "admin": adminUser.username,
            "ontologyJoin": {
                "readonly": [readonlyJoin.status_code, readonlyJoin.json()],
                "revokedAdmin": [revokedJoin.status_code, revokedJoin.json()],
                "anonymous": [
                    anonymousJoin.status_code,
                    anonymousJoin.json(),
                ],
                "admin": adminJoin.status_code,
            },
            "tableAcl": {
                "readonly": readonlyAcl.status_code,
                "revokedAdmin": revokedAcl.status_code,
                "admin": adminAcl.status_code,
            },
        },
    )


async def test_permission_matrix_document_delete_and_adjacent_write_real_bearer(
    client: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """文档写面（#290）：删除 admin-only + 密级边界；相邻 PUT 为现状 sentinel。"""
    from app.domain.models import AuditLog, DocumentCatalog

    adminUser, adminHeaders = await _bearerIdentity(
        dbSession, "admin", tag="matrix-doc-admin"
    )
    readonlyUser, readonlyHeaders = await _bearerIdentity(
        dbSession, "user", tag="matrix-doc-readonly"
    )
    revokedAdmin, revokedAdminHeaders = await _bearerIdentity(
        dbSession, "admin", tag="matrix-doc-revoked"
    )
    await _revokeRoles(dbSession, revokedAdmin.id)
    adminUsername, readonlyUsername = adminUser.username, readonlyUser.username

    async def _noopAsync(*_args: Any, **_kwargs: Any) -> Any:
        return None

    monkeypatch.setattr(
        "app.infrastructure.milvus_client.deleteDocumentChunks",
        lambda _docId: None,
    )
    monkeypatch.setattr(
        "app.services.document_service._deleteV2ShadowChunks",
        lambda _docId: None,
    )
    monkeypatch.setattr(
        "app.services.document_service._deleteGraphContracts", _noopAsync
    )
    monkeypatch.setattr(
        "app.services.document_artifact_cleanup.deleteParseArtifacts",
        _noopAsync,
    )

    suffix = uuid4().hex[:6]

    def _doc(documentId: str, level: str) -> DocumentCatalog:
        return DocumentCatalog(
            document_id=documentId,
            document_name=f"{documentId}.txt",
            document_type="SOP",
            version="v1.0",
            security_level=level,
        )

    target = _doc(f"DOC-MATRIX-{suffix}", "L1")
    secret = _doc(f"DOC-MATRIX-L3-{suffix}", "L3")
    adjacent = _doc(f"DOC-MATRIX-ADJ-{suffix}", "L1")
    dbSession.add_all([target, secret, adjacent])
    await dbSession.commit()
    for item in (target, secret, adjacent):
        await dbSession.refresh(item)
    targetId, secretId, adjacentId = target.id, secret.id, adjacent.id

    readonlyL1 = await client.get(
        f"/api/v1/documents/{targetId}", headers=readonlyHeaders
    )
    readonlyL3 = await client.get(
        f"/api/v1/documents/{secretId}", headers=readonlyHeaders
    )
    adminL3 = await client.get(
        f"/api/v1/documents/{secretId}", headers=adminHeaders
    )
    assert readonlyL1.status_code == 200, readonlyL1.text
    assert readonlyL3.status_code == 403, readonlyL3.text
    assert adminL3.status_code == 200, adminL3.text

    deletePath = f"/api/v1/documents/{targetId}"
    readonlyDelete = await client.delete(deletePath, headers=readonlyHeaders)
    revokedDelete = await client.delete(deletePath, headers=revokedAdminHeaders)
    assert readonlyDelete.status_code == 403, readonlyDelete.text
    assert revokedDelete.status_code == 403, revokedDelete.text
    dbSession.expire_all()
    assert await dbSession.get(DocumentCatalog, targetId) is not None
    adminDelete = await client.delete(deletePath, headers=adminHeaders)
    assert adminDelete.status_code == 204, adminDelete.text
    dbSession.expire_all()
    assert await dbSession.get(DocumentCatalog, targetId) is None
    actors = (
        await dbSession.execute(
            select(AuditLog.actor).where(
                AuditLog.entity_type == "document_catalog",
                AuditLog.entity_id == targetId,
                AuditLog.action == "DELETE",
            )
        )
    ).scalars().all()
    assert actors == [adminUsername]

    adjacentUpdate = await client.put(
        f"/api/v1/documents/{adjacentId}",
        json={"documentName": "普通用户可改（现状）"},
        headers=readonlyHeaders,
    )
    assert adjacentUpdate.status_code == 200, (
        "现状：PUT /documents/{id} 仍对普通登录用户开放（D-B6-04 待裁决）；"
        f"实际 {adjacentUpdate.status_code}: {adjacentUpdate.text}"
    )

    _matrixEvidence(
        "matrix-document.json",
        {
            "auth": "Bearer",
            "admin": adminUsername,
            "readonly": readonlyUsername,
            "clearance": {
                "readonlyL1": readonlyL1.status_code,
                "readonlyL3": readonlyL3.status_code,
                "adminL3": adminL3.status_code,
            },
            "delete": {
                "readonly": [
                    readonlyDelete.status_code,
                    readonlyDelete.json(),
                ],
                "revokedAdmin": [
                    revokedDelete.status_code,
                    revokedDelete.json(),
                ],
                "admin": adminDelete.status_code,
            },
            "adjacentPutDocument": {
                "status": adjacentUpdate.status_code,
                "note": "现状 sentinel：D-B6-04 待业务裁定，不是批准",
            },
        },
    )


async def test_permission_matrix_datasource_maintenance_current_policy_real_bearer(
    client: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """数据源维护权限**现状**（sentinel）：CRUD 仍对任意登录用户开放。

    批准策略未收紧（#286 / INT-02 登记「交产品确认后另批处理」）⇒ 本包只记录
    现状、不加守卫；``PATCH /table-acl`` 已是 admin-only（上一条覆盖）。
    """
    _adminUser, adminHeaders = await _bearerIdentity(
        dbSession, "admin", tag="matrix-ds-admin"
    )
    readonlyUser, readonlyHeaders = await _bearerIdentity(
        dbSession, "user", tag="matrix-ds-readonly"
    )

    class _FakeAdapter:
        async def test(self) -> tuple[bool, str, object | None]:
            return True, "连接成功", ("19", "0", "0.0.0.0")

        async def execute_read_only(self, sql: str, **kwargs: Any) -> list:
            return []

        async def dispose(self) -> None:
            return None

    monkeypatch.setattr(
        "app.services.datasource_service.build_adapter",
        lambda *a, **kw: _FakeAdapter(),
    )

    name = f"matrix-ds-crud-{uuid4().hex[:6]}"
    payload = {
        "name": name,
        "type": "postgresql",
        "host": "db.example.com",
        "port": 5432,
        "databaseName": "appdb",
        "username": "u",
        "password": "p",
        "isActive": True,
        "isDefault": False,
    }
    readonlyCreate = await client.post(
        "/api/v1/datasources", json=payload, headers=readonlyHeaders
    )
    assert readonlyCreate.status_code == 201, (
        "现状：数据源维护写面对普通登录用户开放（待产品裁定）；"
        f"实际 {readonlyCreate.status_code}: {readonlyCreate.text}"
    )
    dsId = readonlyCreate.json()["id"]
    readonlyUpdate = await client.put(
        f"/api/v1/datasources/{dsId}",
        json={"description": "readonly user 可改（现状）"},
        headers=readonlyHeaders,
    )
    assert readonlyUpdate.status_code == 200, readonlyUpdate.text
    readonlyDelete = await client.delete(
        f"/api/v1/datasources/{dsId}", headers=readonlyHeaders
    )
    assert readonlyDelete.status_code == 204, readonlyDelete.text
    adminList = await client.get("/api/v1/datasources", headers=adminHeaders)
    assert adminList.status_code == 200, adminList.text

    _matrixEvidence(
        "matrix-datasource.json",
        {
            "auth": "Bearer",
            "readonly": readonlyUser.username,
            "datasourceCrud": {
                "create": readonlyCreate.status_code,
                "update": readonlyUpdate.status_code,
                "delete": readonlyDelete.status_code,
                "policy": "现状 sentinel：任意登录用户可维护数据源（待产品裁定，不是批准）",
            },
        },
    )


async def test_permission_matrix_data_scope_A_AB_revoked_admin_real_bearer(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """A / A+B / 撤权 / admin 数据范围矩阵（真实 Bearer + 真实授权行）。"""
    from app.domain.models import DataPermissionAssetGrant
    from app.services.data_permission_service import getDataPermissionService
    from app.tests.integration.p009_d07_support import (
        DATABASE,
        OWNER,
        TABLE,
        TABLE_B,
        seedHistory,
        setupAssetWorld,
    )
    from app.tests.integration.test_p0_01_acceptance import (
        _grantAsset,
        _unique,
    )

    _config, user, ds, roleId = await setupAssetWorld(
        dbSession, grants=((TABLE, ["ID", "AMOUNT"]), (TABLE_B, ["ID"]))
    )
    headers = await _mintBearerForUser(dbSession, user)
    sessionId = _unique("s-v152-scope")
    await seedHistory(
        dbSession,
        sessionId=sessionId,
        owner=user.username,
        userId=user.id,
        datasourceId=ds.id,
        rows=[
            {
                "content": "A 范围回答：逾期 2 行 60 件",
                "sql": f"SELECT ID, AMOUNT FROM {OWNER}.{TABLE}",
            },
            {
                "content": "B 范围回答：逾期 3 行 140 件",
                "sql": f"SELECT ID FROM {OWNER}.{TABLE_B}",
            },
        ],
    )

    async def _readA() -> Any:
        return await client.get(
            f"/api/v1/sessions/{sessionId}/messages", headers=headers
        )

    await dbSession.execute(
        delete(DataPermissionAssetGrant).where(
            DataPermissionAssetGrant.datasource_id == ds.id,
            DataPermissionAssetGrant.owner_name == OWNER,
            DataPermissionAssetGrant.object_name == TABLE_B,
        )
    )
    await dbSession.commit()
    getDataPermissionService().clearCache()
    aResp = await _readA()
    assert aResp.status_code == 200, aResp.text
    assert "A 范围回答" in aResp.text
    assert "B 范围回答" not in aResp.text, "A 身份不得看到 B 范围资产回答"

    await _grantAsset(
        dbSession,
        datasourceId=ds.id,
        subjectType="ROLE",
        subjectId=roleId,
        owner=OWNER,
        name=TABLE_B,
        database=DATABASE,
        allowedColumns=["ID"],
    )
    getDataPermissionService().clearCache()
    abResp = await _readA()
    assert abResp.status_code == 200, abResp.text
    assert "A 范围回答" in abResp.text and "B 范围回答" in abResp.text

    await dbSession.execute(
        delete(DataPermissionAssetGrant).where(
            DataPermissionAssetGrant.datasource_id == ds.id
        )
    )
    await dbSession.commit()
    getDataPermissionService().clearCache()
    revokedResp = await _readA()
    assert revokedResp.status_code == 403, revokedResp.text

    _adminUser, adminHeaders = await _bearerIdentity(
        dbSession, "admin", tag="matrix-scope-admin"
    )
    adminResp = await client.get(
        f"/api/v1/sessions/{sessionId}/messages", headers=adminHeaders
    )
    assert adminResp.status_code == 200, adminResp.text
    assert "A 范围回答" in adminResp.text and "B 范围回答" in adminResp.text

    _matrixEvidence(
        "matrix-data-scope.json",
        {
            "auth": "Bearer",
            "subject": user.username,
            "A": {
                "status": aResp.status_code,
                "B_visible": "B 范围回答" in aResp.text,
            },
            "A+B": {
                "status": abResp.status_code,
                "B_visible": "B 范围回答" in abResp.text,
            },
            "revoked": [revokedResp.status_code, revokedResp.json()],
            "admin": {
                "status": adminResp.status_code,
                "B_visible": "B 范围回答" in adminResp.text,
            },
        },
    )
