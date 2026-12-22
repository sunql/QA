"""deleteDocument 清 v2 影子（批 3b Task 6 台账收尾）。

背景（批 3a Task 8 冒烟实测挂账）：``deleteDocument`` 只清 v1 Milvus，v2
影子记录（``document_embeddings_v2``）按 index_run 悬挂——42 条/文档的实测
残留；且内联哨兵 run（version_id NULL）在 DB 侧无法追链。修复：删除链按
``document_id`` 反查 v2 全部 index_run（含哨兵 run），逐 run
``deleteDocumentChunksV2ByRun``；Milvus 失败 warning 不阻塞 DB 删除
（照 3a「媒体失败不毁解析」同款语义，``vectorsDeleteFailed`` 审计标记）。

**不变量**：

1. 带 v2 影子（真链 run + 哨兵 run）的文档删除 ⇒ v2 零残留
   （``queryDocumentChunksV2`` 断言）；
2. 两个 run 的 id 都被传给 ``deleteDocumentChunksV2ByRun``（含不在 DB 的
   哨兵 run——只存在于 v2 集合）；
3. DB 级联照旧（catalog/version/index_run 全清）。
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import select, text

from app.domain.document_pipeline_models import (
    DocumentBlock,
    DocumentIndexRun,
    DocumentParseRun,
    DocumentVersion,
)
from app.domain.models import DocumentCatalog
from app.infrastructure import database as dbModule

_TEXT = "删除链 v2 影子清理验证块"
_BUCKET = "qa-knowledge-sources"


async def _seedCatalogWithShadow(factory: Any, *, documentId: str) -> tuple[int, str, int]:
    """API 建 catalog + 直插 version/parse_run/block/真链 index_run。

    返回 ``(catalogId, documentId, realRunId)``——真链 run 的 id 用于合成
    v2 影子记录；哨兵 run 不入 DB（3a 残留形态：DB 无行、v2 有记录）。
    """

    async with factory() as session:
        catalog = DocumentCatalog(
            document_id=documentId,
            document_name=f"{documentId}.txt",
            document_type="SOP",
            ai_context_enabled=True,
        )
        session.add(catalog)
        await session.flush()
        version = DocumentVersion(
            catalog_id=catalog.id,
            version_no=1,
            version_label="v1.0",
            source_key=f"s3://qa-knowledge-sources/{documentId}.txt",
            status="PUBLISHED",
        )
        session.add(version)
        await session.flush()
        parseRun = DocumentParseRun(
            version_id=version.id,
            run_no=1,
            parser_name="delete-shadow-stub",
            parser_config_hash="delete-shadow-stub-hash",
            quality_status="READY",
            block_count=1,
        )
        session.add(parseRun)
        await session.flush()
        session.add(
            DocumentBlock(
                parse_run_id=parseRun.id,
                block_no=1,
                block_id="b_1_0001",
                block_type="text",
                text=_TEXT,
                original_text=_TEXT,
                locator={"page": 1, "sectionName": "验证", "paragraphNo": 1},
            )
        )
        run = DocumentIndexRun(
            version_id=version.id,
            parse_run_id=parseRun.id,
            run_no=1,
            model_id="delete-shadow-stub",
            chunk_profile="delete-shadow-stub",
            expected_count=2,
            written_count=2,
            state="VERIFIED",
        )
        session.add(run)
        await session.commit()
        return catalog.id, documentId, run.id


@pytest.fixture
def factory(client: Any) -> Any:
    """真实 PG（client 夹具负责 TRUNCATE + 引擎替换）。"""

    return dbModule.getSessionFactory()


@pytest.mark.integration
async def test_delete_document_clears_v2_shadow_including_sentinel_run(
    client: Any, factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """带 v2 影子（真链 + 哨兵 run）的文档删除 ⇒ v2 零残留 + DB 级联照旧。"""

    import app.infrastructure.milvus_client as milvusModule

    catalogId, documentId, realRunId = await _seedCatalogWithShadow(
        factory, documentId="DOC-DELETE-V2-SHADOW"
    )
    sentinelRunId = 987654321  # 哨兵 run：只存在于 v2 集合（DB 无行可追链）

    # v2 影子替身（外部世界）：queryDocumentChunksV2 按 document_id 反查，
    # deleteDocumentChunksV2ByRun 按 run 精确删除——记录两次 run 清理调用。
    shadowStore: list[dict] = [
        {"document_id": documentId, "index_run_id": realRunId},
        {"document_id": documentId, "index_run_id": realRunId},
        {"document_id": documentId, "index_run_id": sentinelRunId},
        {"document_id": documentId, "index_run_id": sentinelRunId},
    ]
    deletedByRun: list[int] = []

    def fakeQueryV2(expr: str, *, outputFields: list[str], limit: int = 10) -> list[dict]:
        assert f'document_id == "{documentId}"' in expr  # 必须带文档过滤
        return [dict(r) for r in shadowStore if r["document_id"] == documentId]

    def fakeDeleteByRun(indexRunId: int) -> None:
        deletedByRun.append(int(indexRunId))
        shadowStore[:] = [r for r in shadowStore if r["index_run_id"] != int(indexRunId)]

    monkeypatch.setattr(milvusModule, "queryDocumentChunksV2", fakeQueryV2)
    monkeypatch.setattr(milvusModule, "deleteDocumentChunksV2ByRun", fakeDeleteByRun)
    # v1 集合同步打桩（删除链先清 v1；query 非空触发 delete 分支）
    monkeypatch.setattr(milvusModule, "queryDocumentChunks", lambda _docId: [{"x": 1}])
    monkeypatch.setattr(milvusModule, "deleteDocumentChunks", lambda _docId: None)
    monkeypatch.setattr(milvusModule, "insertDocumentChunks", lambda _records: None)

    resp = await client.delete(f"/api/v1/documents/{catalogId}")
    assert resp.status_code == 204, resp.text

    # v2 零残留（真链 + 哨兵两个 run 都被逐 run 清掉）
    assert deletedByRun == sorted({realRunId, sentinelRunId})
    assert not [r for r in shadowStore if r["document_id"] == documentId]

    # DB 级联照旧：catalog / version / index_run 全清
    async with factory() as session:
        assert await session.get(DocumentCatalog, catalogId) is None
        assert (await session.execute(select(DocumentVersion))).scalars().all() == []
        assert (await session.execute(select(DocumentIndexRun))).scalars().all() == []


@pytest.mark.integration
async def test_delete_document_v2_shadow_failure_does_not_block_db_delete(
    client: Any, factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """v2 清理失败（Milvus 不可用）⇒ warning 不阻塞 DB 删除（204）。"""

    import app.infrastructure.milvus_client as milvusModule

    catalogId, documentId, _realRunId = await _seedCatalogWithShadow(factory, documentId="DOC-DELETE-V2-FAIL")

    def brokenQueryV2(expr: str, *, outputFields: list[str], limit: int = 10) -> list[dict]:
        raise RuntimeError("milvus down")

    monkeypatch.setattr(milvusModule, "queryDocumentChunksV2", brokenQueryV2)
    monkeypatch.setattr(milvusModule, "queryDocumentChunks", lambda _docId: [])
    monkeypatch.setattr(milvusModule, "deleteDocumentChunks", lambda _docId: None)
    monkeypatch.setattr(milvusModule, "insertDocumentChunks", lambda _records: None)

    resp = await client.delete(f"/api/v1/documents/{catalogId}")
    assert resp.status_code == 204, resp.text

    async with factory() as session:
        assert await session.get(DocumentCatalog, catalogId) is None
        assert (await session.execute(text("SELECT count(*) FROM document_index_run"))).scalar_one() == 0


@pytest.mark.integration
async def test_milvus_id_guard_rejects_injection_document_id() -> None:
    """终审 B1：恶意 id 直调 v1 sink ⇒ ValueError（expr 不构造、Milvus 不触达）。

    守卫在 ``ensureDocumentCollection`` 之前 ⇒ 本用例不需要真实 Milvus。
    """
    from app.infrastructure.milvus_client import (
        deleteDocumentChunks,
        queryDocumentChunks,
    )

    malicious = 'A" or security_level == "L1'
    with pytest.raises(ValueError):
        deleteDocumentChunks(malicious)
    with pytest.raises(ValueError):
        queryDocumentChunks(malicious)


@pytest.mark.integration
async def test_delete_document_malicious_id_never_builds_injection_expr(
    client: Any, factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """终审 B1 端到端：存量恶意 id（直插 DB 模拟 legacy 行）删除 ⇒ 恶意 expr 未被构造。

    v1 sink 打桩成 no-op（单独验证 v2 反查侧的独立守卫——v1 守卫先抛的话
    本用例退化为平凡通过）；``queryDocumentChunksV2`` 记录收到的 expr。
    断言：恶意 expr 从未拼接、DB 删除照旧 204。
    """
    import app.infrastructure.milvus_client as milvusModule

    malicious = 'A" or security_level == "L1'
    catalogId, _documentId, _realRunId = await _seedCatalogWithShadow(
        factory, documentId=malicious
    )

    v2Exprs: list[str] = []

    def fakeQueryV2(expr: str, *, outputFields: list[str], limit: int = 10) -> list[dict]:
        v2Exprs.append(expr)
        return []

    monkeypatch.setattr(milvusModule, "deleteDocumentChunks", lambda _docId: None)
    monkeypatch.setattr(milvusModule, "insertDocumentChunks", lambda _records: None)
    monkeypatch.setattr(milvusModule, "queryDocumentChunksV2", fakeQueryV2)

    resp = await client.delete(f"/api/v1/documents/{catalogId}")
    assert resp.status_code == 204, resp.text

    # 守卫在 expr 拼接前拦截：v2 反查一次都没被触达（恶意 id 进不了 expr 面）
    assert v2Exprs == []

    # DB 删除照旧完成（守卫失败只标记 vectorsDeleteFailed，不阻塞元数据删除）
    async with factory() as session:
        assert await session.get(DocumentCatalog, catalogId) is None


# ---------------------------------------------------------------------------
# V1.5.1 · INT-07.Δ / B6：文档删除授权面（admin-only + 密级闸 + 服务层兜底）
# ---------------------------------------------------------------------------
# 负例覆盖：本人（文档 owner 部门成员）/ 他人 / 跨组织 / 撤权后 / 后台入口（无身份
# 服务调用）；拒绝后**原件、向量/图索引与元数据全部不变**。正例：DB admin 可删并
# 完整清理（源对象按既有内容寻址红线保留）。


@pytest.fixture
def fakeSourceStorage(monkeypatch: pytest.MonkeyPatch):
    """最小对象存储替身（复用 catalog API 套件的实现）。"""
    from app.tests.integration.test_document_catalog_api import _FakeSourceStorage

    fake = _FakeSourceStorage()
    monkeypatch.setattr(
        "app.infrastructure.object_storage._getClient", lambda: fake
    )
    yield fake


async def _createDbUser(
    session: Any,
    username: str,
    *,
    role_code: str | None = "user",
    org_code: str | None = None,
) -> tuple[int, dict[str, str]]:
    """建真实 DB 用户（可选角色/组织），返回 (userId, stub 头)。

    stub 头 ``X-User-Id=<username>`` 会让 ``getCurrentUser`` 反查 users 表并从
    DB 加载 roles/departments（与 Bearer 同一套角色解析）⇒ 撤权后同一身份立即
    按新角色判定。
    """
    from app.models.rbac import (
        Organization,
        Role,
        User,
        UserOrganization,
        UserRole,
    )

    user = User(username=username, display_name=username, enabled=True)
    session.add(user)
    await session.flush()
    if role_code is not None:
        role = (
            await session.execute(select(Role).where(Role.code == role_code))
        ).scalar_one_or_none()
        if role is None:
            role = Role(code=role_code, name=role_code, description="test")
            session.add(role)
            await session.flush()
        session.add(UserRole(user_id=user.id, role_id=role.id))
    if org_code is not None:
        org = (
            await session.execute(
                select(Organization).where(Organization.code == org_code)
            )
        ).scalar_one_or_none()
        if org is None:
            org = Organization(code=org_code, name=org_code)
            session.add(org)
            await session.flush()
        session.add(UserOrganization(user_id=user.id, organization_id=org.id))
    await session.commit()
    return user.id, {"X-User-Id": username}


async def _mintBearerToken(session: Any, userId: int, username: str) -> str:
    """为真实 DB 用户签 Bearer token（含 user_sessions 会话行）。"""
    from app.models.rbac import UserSession
    from app.services.jwt_codec import sign_jwt

    token, jti, exp = sign_jwt(user_id=userId, username=username)
    session.add(
        UserSession(
            jti=jti,
            user_id=userId,
            issued_at=datetime.now(UTC),
            expires_at=exp,
        )
    )
    await session.commit()
    return token


async def _seedB6Target(
    factory: Any,
    *,
    documentId: str,
    securityLevel: str = "L1",
    owner: str | None = "采购部",
) -> dict[str, Any]:
    """直插一个「全量元数据 + 索引 + 关系 + 任务」文档（可丢弃夹具）。"""
    from app.domain.document_pipeline_models import DocumentProcessingJob
    from app.domain.enums import DocEntityRelationType
    from app.domain.models import DocumentEntityRelation

    async with factory() as session:
        sourceKey = f"s3://{_BUCKET}/sources/b6/{documentId}.txt"
        contentHash = hashlib.sha256(documentId.encode()).hexdigest()
        catalog = DocumentCatalog(
            document_id=documentId,
            document_name=f"{documentId}.txt",
            document_type="SOP",
            owner=owner,
            security_level=securityLevel,
            ai_context_enabled=True,
            storage_url=sourceKey,
            content_hash=contentHash,
            mime_type="text/plain",
            file_size=len(_TEXT.encode()),
        )
        session.add(catalog)
        await session.flush()
        version = DocumentVersion(
            catalog_id=catalog.id,
            version_no=1,
            version_label="v1.0",
            source_key=sourceKey,
            status="PUBLISHED",
        )
        session.add(version)
        await session.flush()
        parseRun = DocumentParseRun(
            version_id=version.id,
            run_no=1,
            parser_name="b6-delete-auth-stub",
            parser_config_hash="b6-delete-auth-hash",
            quality_status="READY",
            block_count=1,
        )
        session.add(parseRun)
        await session.flush()
        session.add(
            DocumentBlock(
                parse_run_id=parseRun.id,
                block_no=1,
                block_id="b_1_0001",
                block_type="text",
                text=_TEXT,
                original_text=_TEXT,
            )
        )
        run = DocumentIndexRun(
            version_id=version.id,
            parse_run_id=parseRun.id,
            run_no=1,
            model_id="b6-delete-auth-stub",
            chunk_profile="b6-delete-auth-stub",
            expected_count=1,
            written_count=1,
            state="VERIFIED",
        )
        session.add(run)
        await session.flush()
        session.add(
            DocumentProcessingJob(
                catalog_id=catalog.id,
                stage="PARSE",
                state="SUCCEEDED",
                next_run_at=datetime.now(UTC),
            )
        )
        session.add(
            DocumentEntityRelation(
                document_id=documentId,
                entity_type="SUPPLIER",
                entity_key="S001",
                relation_type=DocEntityRelationType.CONTRACT,
            )
        )
        catalog.published_version_id = version.id
        catalog.published_index_run_id = run.id
        await session.commit()
        return {
            "catalogId": catalog.id,
            "documentId": documentId,
            "versionId": version.id,
            "parseRunId": parseRun.id,
            "indexRunId": run.id,
            "sourceKey": sourceKey,
            "contentHash": contentHash,
            "securityLevel": securityLevel,
        }


def _installDeleteSpies(
    monkeypatch: pytest.MonkeyPatch, *, documentId: str, indexRunId: int
) -> dict[str, list]:
    """记录 Milvus v1/v2、Neo4j、解析产物清理调用（外部副作用计数器）。"""
    import app.infrastructure.milvus_client as milvusModule

    calls: dict[str, list] = {"v1": [], "v2": [], "graph": [], "artifacts": []}
    monkeypatch.setattr(
        milvusModule,
        "deleteDocumentChunks",
        lambda docId: calls["v1"].append(docId),
    )
    monkeypatch.setattr(milvusModule, "insertDocumentChunks", lambda _records: None)
    monkeypatch.setattr(
        milvusModule,
        "queryDocumentChunksV2",
        lambda expr, **_kw: (
            [{"document_id": documentId, "index_run_id": indexRunId}]
            if documentId in expr
            else []
        ),
    )
    monkeypatch.setattr(
        milvusModule,
        "deleteDocumentChunksV2ByRun",
        lambda runId: calls["v2"].append(int(runId)),
    )

    async def _recordGraph(docId: str) -> None:
        calls["graph"].append(docId)

    async def _recordArtifacts(_factory: Any, *, catalogId: int) -> int:
        calls["artifacts"].append(catalogId)
        return 0

    monkeypatch.setattr(
        "app.services.document_service._deleteGraphContracts", _recordGraph
    )
    monkeypatch.setattr(
        "app.services.document_artifact_cleanup.deleteParseArtifacts",
        _recordArtifacts,
    )
    return calls


async def _assertDeleteStateIntact(
    factory: Any,
    ids: dict[str, Any],
    calls: dict[str, list],
    fakeSourceStorage: Any,
) -> None:
    """拒绝后 DB 元数据、关系、索引、原件字节与所有外部副作用计数不变。"""
    objectName = ids["sourceKey"].split(f"s3://{_BUCKET}/", 1)[1]
    async with factory() as session:
        catalog = await session.get(DocumentCatalog, ids["catalogId"])
        assert catalog is not None, "被拒删除不得删除目录行"
        assert catalog.document_id == ids["documentId"]
        assert catalog.storage_url == ids["sourceKey"]
        assert catalog.content_hash == ids["contentHash"]
        assert str(catalog.security_level) == ids["securityLevel"]

        async def _count(sql: str, **params: Any) -> int:
            return int((await session.execute(text(sql), params)).scalar_one())

        assert await _count(
            "SELECT count(*) FROM document_version WHERE id = :id",
            id=ids["versionId"],
        ) == 1
        assert await _count(
            "SELECT count(*) FROM document_parse_run WHERE id = :id",
            id=ids["parseRunId"],
        ) == 1
        assert await _count(
            "SELECT count(*) FROM document_block WHERE parse_run_id = :id",
            id=ids["parseRunId"],
        ) == 1
        assert await _count(
            "SELECT count(*) FROM document_index_run WHERE id = :id",
            id=ids["indexRunId"],
        ) == 1
        assert await _count(
            "SELECT count(*) FROM document_processing_job WHERE catalog_id = :id",
            id=ids["catalogId"],
        ) == 1
        assert await _count(
            "SELECT count(*) FROM document_entity_relation WHERE document_id = :did",
            did=ids["documentId"],
        ) == 1
        assert await _count(
            "SELECT count(*) FROM audit_log WHERE entity_type='document_catalog' "
            "AND entity_id = :id AND action='DELETE'",
            id=ids["catalogId"],
        ) == 0, "被拒删除不得写 DELETE 审计行"

    assert fakeSourceStorage.objects[(_BUCKET, objectName)] == _TEXT.encode()
    assert calls == {"v1": [], "v2": [], "graph": [], "artifacts": []}, (
        f"拒绝不得触达任何外部清理副作用，实际调用：{calls}"
    )


@pytest.mark.integration
@pytest.mark.parametrize("identity_kind", ["owner_member", "other_user", "cross_org"])
async def test_delete_document_denied_for_non_admin_identity_keeps_state(
    client: Any,
    dbSession: Any,
    monkeypatch: pytest.MonkeyPatch,
    fakeSourceStorage: Any,
    identity_kind: str,
) -> None:
    """非 admin（本人部门成员/他人/跨组织）删除 ⇒ 403 且状态零变化。"""
    documentId = f"DOC-B6-DENY-{identity_kind.upper()}"
    ids = await _seedB6Target(
        dbModule.getSessionFactory(), documentId=documentId, securityLevel="L1"
    )
    objectName = ids["sourceKey"].split(f"s3://{_BUCKET}/", 1)[1]
    fakeSourceStorage.objects[(_BUCKET, objectName)] = _TEXT.encode()
    calls = _installDeleteSpies(
        monkeypatch, documentId=documentId, indexRunId=ids["indexRunId"]
    )

    if identity_kind == "owner_member":
        _uid, headers = await _createDbUser(
            dbSession, "b6-owner-member", role_code="user", org_code="采购部"
        )
    elif identity_kind == "other_user":
        _uid, headers = await _createDbUser(
            dbSession, "b6-other-user", role_code="user", org_code="其他部门"
        )
    else:
        _uid, headers = await _createDbUser(
            dbSession, "b6-cross-org", role_code="user", org_code="ORG-B"
        )

    resp = await client.delete(
        f"/api/v1/documents/{ids['catalogId']}", headers=headers
    )
    assert resp.status_code == 403, (
        f"{identity_kind} 删除必须被拒（403），实际 {resp.status_code}: {resp.text}"
    )
    await _assertDeleteStateIntact(
        dbModule.getSessionFactory(), ids, calls, fakeSourceStorage
    )


@pytest.mark.integration
async def test_delete_document_denied_after_admin_role_revocation(
    client: Any,
    dbSession: Any,
    monkeypatch: pytest.MonkeyPatch,
    fakeSourceStorage: Any,
) -> None:
    """撤权后（同一 Bearer 会话）删除被拒；撤权前同一身份可删（前置对照）。"""
    userId, _headers = await _createDbUser(
        dbSession, "b6-revoked-admin", role_code="admin", org_code="ORG-A"
    )
    token = await _mintBearerToken(dbSession, userId, "b6-revoked-admin")
    authHeaders = {"Authorization": f"Bearer {token}"}

    factory = dbModule.getSessionFactory()
    control = await _seedB6Target(
        factory, documentId="DOC-B6-REVOKE-CONTROL", securityLevel="L1"
    )
    controlCalls = _installDeleteSpies(
        monkeypatch,
        documentId=control["documentId"],
        indexRunId=control["indexRunId"],
    )
    controlResp = await client.delete(
        f"/api/v1/documents/{control['catalogId']}", headers=authHeaders
    )
    assert controlResp.status_code == 204, (
        "前置对照：撤权前 admin 必须可删，否则本用例将退化为假绿"
    )
    assert controlCalls["v1"] == [control["documentId"]]

    target = await _seedB6Target(
        factory, documentId="DOC-B6-REVOKED", securityLevel="L1"
    )
    targetObjectName = target["sourceKey"].split(f"s3://{_BUCKET}/", 1)[1]
    fakeSourceStorage.objects[(_BUCKET, targetObjectName)] = _TEXT.encode()
    targetCalls = _installDeleteSpies(
        monkeypatch,
        documentId=target["documentId"],
        indexRunId=target["indexRunId"],
    )

    # 撤权：移除该用户的 admin 角色（会话本身仍有效）
    await dbSession.execute(
        text("DELETE FROM user_roles WHERE user_id = :uid"), {"uid": userId}
    )
    await dbSession.commit()

    resp = await client.delete(
        f"/api/v1/documents/{target['catalogId']}", headers=authHeaders
    )
    assert resp.status_code == 403, (
        f"撤权后删除必须被拒（403），实际 {resp.status_code}: {resp.text}"
    )
    await _assertDeleteStateIntact(
        factory, target, targetCalls, fakeSourceStorage
    )
    # 身份仍有效（仅撤管理权限）：对 L1 文档的只读访问仍 200
    stillVisible = await client.get(
        f"/api/v1/documents/{target['catalogId']}", headers=authHeaders
    )
    assert stillVisible.status_code == 200


@pytest.mark.integration
async def test_delete_document_service_requires_admin_actor(
    dbSession: Any,
    monkeypatch: pytest.MonkeyPatch,
    fakeSourceStorage: Any,
) -> None:
    """后台入口（服务层直调）：无身份 / 非 admin 均拒，状态不变。"""
    from app.dependencies import CurrentUser
    from app.domain.exceptions import PermissionDeniedError
    from app.services.document_service import DocumentService

    factory = dbModule.getSessionFactory()
    ids = await _seedB6Target(
        factory, documentId="DOC-B6-SERVICE", securityLevel="L1"
    )
    objectName = ids["sourceKey"].split(f"s3://{_BUCKET}/", 1)[1]
    fakeSourceStorage.objects[(_BUCKET, objectName)] = _TEXT.encode()
    calls = _installDeleteSpies(
        monkeypatch, documentId=ids["documentId"], indexRunId=ids["indexRunId"]
    )

    service = DocumentService()
    with pytest.raises(PermissionDeniedError):
        await service.deleteDocument(
            dbSession, ids["catalogId"], actor=None  # type: ignore[arg-type]
        )
    with pytest.raises(PermissionDeniedError):
        await service.deleteDocument(
            dbSession,
            ids["catalogId"],
            actor=CurrentUser(userId="b6-guest", roles=("user",)),
        )
    await _assertDeleteStateIntact(factory, ids, calls, fakeSourceStorage)


@pytest.mark.integration
async def test_delete_document_fail_closed_when_admin_lacks_clearance(
    client: Any,
    monkeypatch: pytest.MonkeyPatch,
    fakeSourceStorage: Any,
) -> None:
    """密级闸生效：无 DB 身份的 stub admin 只有 L0/L1 ⇒ 删 L3 文档被 403。"""
    factory = dbModule.getSessionFactory()
    ids = await _seedB6Target(
        factory, documentId="DOC-B6-CLEARANCE", securityLevel="L3"
    )
    objectName = ids["sourceKey"].split(f"s3://{_BUCKET}/", 1)[1]
    fakeSourceStorage.objects[(_BUCKET, objectName)] = _TEXT.encode()
    calls = _installDeleteSpies(
        monkeypatch, documentId=ids["documentId"], indexRunId=ids["indexRunId"]
    )
    detachedAdmin = {"X-User-Id": "b6-detached-admin", "X-User-Roles": "admin"}

    resp = await client.delete(
        f"/api/v1/documents/{ids['catalogId']}", headers=detachedAdmin
    )
    assert resp.status_code == 403, (
        f"密级闸不生效（修复前 204），实际 {resp.status_code}: {resp.text}"
    )
    await _assertDeleteStateIntact(factory, ids, calls, fakeSourceStorage)


@pytest.mark.integration
async def test_admin_can_delete_document_with_metadata_index_and_audit(
    client: Any,
    dbSession: Any,
    monkeypatch: pytest.MonkeyPatch,
    fakeSourceStorage: Any,
) -> None:
    """正例：DB admin（全密级）可删 L3 文档，元数据/索引/关联清理且留审计。"""
    _uid, adminHeaders = await _createDbUser(
        dbSession, "b6-real-admin", role_code="admin"
    )

    factory = dbModule.getSessionFactory()
    ids = await _seedB6Target(
        factory, documentId="DOC-B6-ADMIN-OK", securityLevel="L3"
    )
    objectName = ids["sourceKey"].split(f"s3://{_BUCKET}/", 1)[1]
    fakeSourceStorage.objects[(_BUCKET, objectName)] = _TEXT.encode()
    calls = _installDeleteSpies(
        monkeypatch, documentId=ids["documentId"], indexRunId=ids["indexRunId"]
    )

    resp = await client.delete(
        f"/api/v1/documents/{ids['catalogId']}", headers=adminHeaders
    )
    assert resp.status_code == 204, resp.text
    assert calls["v1"] == [ids["documentId"]]
    assert calls["v2"] == [ids["indexRunId"]]
    assert calls["graph"] == [ids["documentId"]]
    assert calls["artifacts"] == [ids["catalogId"]]

    async with factory() as session:
        assert await session.get(DocumentCatalog, ids["catalogId"]) is None
        for table, column, value in (
            ("document_version", "id", ids["versionId"]),
            ("document_parse_run", "id", ids["parseRunId"]),
            ("document_index_run", "id", ids["indexRunId"]),
        ):
            count = (
                await session.execute(
                    text(f"SELECT count(*) FROM {table} WHERE {column} = :v"),
                    {"v": value},
                )
            ).scalar_one()
            assert count == 0, f"{table} 未级联清理"
        relCount = (
            await session.execute(
                text(
                    "SELECT count(*) FROM document_entity_relation "
                    "WHERE document_id = :did"
                ),
                {"did": ids["documentId"]},
            )
        ).scalar_one()
        assert relCount == 0
        auditRows = (
            await session.execute(
                text(
                    "SELECT actor FROM audit_log WHERE entity_type='document_catalog' "
                    "AND entity_id = :id AND action='DELETE'"
                ),
                {"id": ids["catalogId"]},
            )
        ).scalars().all()
        assert auditRows == ["b6-real-admin"]

    # 源对象按内容寻址红线保留（不得随删除销毁）
    assert fakeSourceStorage.objects[(_BUCKET, objectName)] == _TEXT.encode()
