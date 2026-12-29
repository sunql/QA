"""V1.5.2 C4 · ONT-08 增量：发起入口 / 关系接 C1 / 撤权 / 批量作废（真实 PG）。

覆盖的验收编号
--------------
===========  ==================================================================
C01         受限表与过期 / 受限文档 ⇒ 不进 scope、不进 prompt（连 id 都不出现）
C02         无效回复 / 模型超时 ⇒ 标无效 / FAILED，**保留计量**
C03         同表同文档重复运行 ⇒ 不产生重复候选，拒绝历史可查
C04         接受对象与关系候选 ⇒ 只入草稿（C1），规则 ⇒ 仍等 B2 审阅契约
C05         生成后撤权 ⇒ 候选不可见；超时重试 ⇒ 不重复入库 / 不漏计调用
C07         权限不足 / 依赖不可用 ⇒ 明确拒绝，不把未知状态当成功
C08         停生成保留人工决定；未发布候选按批作废；草稿可撤销
C09         先驳回后重复提取，再采纳另一条 ⇒ 仅改草稿、不触发发布
===========  ==================================================================

⚠️ 全部走真实 PostgreSQL（``conftest.py`` 的 ``client`` / ``dbSession``）。
⚠️ **新增 integration 测试文件** ⇒ 合并后需重算 CI 基线（交 B5 统一核对）。
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.knowledge_draft_models import KnowledgeDraftChange
from app.domain.models import (
    OntologyClass,
    OntologyRelation,
)
from app.domain.semantic_release_models import SemanticRelease
from app.tests.integration._v152_ont08_support import (
    ADMIN,
    PREFIX,
    READER,
    buildModelingApp,
    candidateJson,
    installFakeModel,
    runOnce,
    seedDocument,
    seedLiveClass,
    seedModelingData,
)

pytestmark = pytest.mark.asyncio


@pytest.fixture()
async def modelingClient(
    monkeypatch: pytest.MonkeyPatch,
    client: AsyncClient,
) -> AsyncIterator[AsyncClient]:
    """建模 + 草稿开关**打开**的测试客户端（路由注册在建 app 时判定）。"""
    monkeypatch.setenv("ENABLE_ONTOLOGY_MODELING", "true")
    monkeypatch.setenv("ENABLE_KNOWLEDGE_DRAFT", "true")
    getSettings.cache_clear()
    app = buildModelingApp()
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        yield ac
    getSettings.cache_clear()


def _multiCandidates(*items: dict[str, Any]) -> str:
    """多条候选合成一个模型回复。"""
    bodies = [
        json.loads(candidateJson(**item))["candidates"][0] for item in items
    ]
    return json.dumps({"candidates": bodies}, ensure_ascii=False)


async def _candidates(client: AsyncClient) -> list[dict[str, Any]]:
    response = await client.get(f"{PREFIX}/candidates", headers=ADMIN)
    assert response.status_code == 200, response.text
    return response.json()


# ---------------------------------------------------------------------------
# C01 · 授权范围：受限表 / 过期 / 受限文档不进 scope，也不进 prompt
# ---------------------------------------------------------------------------


async def test_scope_excludes_expired_and_restricted_documents(
    dbSession: AsyncSession,
) -> None:
    """混入过期 / 归档 / 关 AI / L2 / L3 文档 ⇒ 只留当前身份可见的。"""
    from app.dependencies import CurrentUser
    from app.models.rbac import User
    from app.services.ontology_modeling.modeling_scope import resolveScope

    ids = await seedModelingData(dbSession)
    await seedDocument(dbSession, "DOC-ACTIVE-L1")
    await seedDocument(dbSession, "DOC-EXPIRED", status="EXPIRED")
    await seedDocument(dbSession, "DOC-ARCHIVED", status="ARCHIVED")
    await seedDocument(dbSession, "DOC-AI-OFF", aiContextEnabled=False)
    await seedDocument(dbSession, "DOC-L2", securityLevel="L2")
    await seedDocument(dbSession, "DOC-L3", securityLevel="L3")

    admin = CurrentUser(
        userId="ont08-admin",
        roles=("user", "admin"),
        departments=(),
        dbUserId=ids["userId"],
    )
    allDocs = [
        "DOC-ACTIVE-L1",
        "DOC-EXPIRED",
        "DOC-ARCHIVED",
        "DOC-AI-OFF",
        "DOC-L2",
        "DOC-L3",
    ]
    adminScope = await resolveScope(
        dbSession, actor=admin, sourceId=ids["sourceId"], documentIds=allDocs
    )
    assert sorted(doc.document_id for doc in adminScope.documents) == [
        "DOC-ACTIVE-L1",
        "DOC-L2",
        "DOC-L3",
    ]
    adminFacts = json.dumps(adminScope.asFacts(), ensure_ascii=False)
    for excluded in ("DOC-EXPIRED", "DOC-ARCHIVED", "DOC-AI-OFF"):
        assert excluded not in adminFacts

    reader = User(username="ont08-grant-reader", display_name="reader")
    dbSession.add(reader)
    await dbSession.commit()
    await dbSession.refresh(reader)
    readerActor = CurrentUser(
        userId=reader.username,
        roles=("user",),
        departments=(),
        dbUserId=reader.id,
    )
    readerScope = await resolveScope(
        dbSession, actor=readerActor, sourceId=ids["sourceId"], documentIds=allDocs
    )
    # 普通用户只有 L0/L1 ⇒ L2 / L3 也剔除（连 id 都不出现）。
    assert [doc.document_id for doc in readerScope.documents] == ["DOC-ACTIVE-L1"]
    readerFacts = json.dumps(readerScope.asFacts(), ensure_ascii=False)
    for excluded in (
        "DOC-EXPIRED",
        "DOC-ARCHIVED",
        "DOC-AI-OFF",
        "DOC-L2",
        "DOC-L3",
    ):
        assert excluded not in readerFacts
    assert readerFacts.count('"kind": "document"') == 1


async def test_run_with_mixed_restricted_documents_sends_only_authorized_ids(
    modelingClient: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """HTTP 全链路：过期 / 关 AI 的文档不进运行范围、不进 prompt。"""
    ids = await seedModelingData(dbSession)
    await seedDocument(dbSession, "DOC-OK")
    await seedDocument(dbSession, "DOC-EXPIRED", status="EXPIRED")
    await seedDocument(dbSession, "DOC-AI-OFF", aiContextEnabled=False)
    fake = installFakeModel(
        monkeypatch,
        [
            candidateJson(
                sourceRefs=[
                    {"kind": "document", "documentId": "DOC-OK", "documentVersion": "v1.0"}
                ],
                reason="来自制度文档",
            )
        ],
    )

    run = await runOnce(
        modelingClient,
        ids["sourceId"],
        document_ids=["DOC-OK", "DOC-EXPIRED", "DOC-AI-OFF"],
    )
    assert run["status"] == "SUCCEEDED"
    assert run["documentIds"] == ["DOC-OK"]
    assert run["tableNames"] == ["T_PO"]

    sent = json.dumps(
        [
            {"role": message.role, "content": message.content}
            for call in fake.calls
            for message in call
        ],
        ensure_ascii=False,
    )
    assert "DOC-OK" in sent
    assert "DOC-EXPIRED" not in sent
    assert "DOC-AI-OFF" not in sent

    candidates = await _candidates(modelingClient)
    assert len(candidates) == 1
    assert [ref["documentId"] for ref in candidates[0]["sourceRefs"]] == ["DOC-OK"]


# ---------------------------------------------------------------------------
# C02 / C05 · 无效回复保留计量；模型超时重试不重复入库
# ---------------------------------------------------------------------------


async def test_unparseable_reply_records_metering_and_retry_recovers(
    modelingClient: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """回复不可解析 ⇒ FAILED 运行**照样记 token / cost**；重试成功。"""
    ids = await seedModelingData(dbSession)
    installFakeModel(monkeypatch, ["not-json-at-all", candidateJson()])

    first = await runOnce(modelingClient, ids["sourceId"])
    assert first["status"] == "FAILED"
    assert first["promptTokens"] == 120
    assert first["completionTokens"] == 45
    assert first["cost"] > 0
    assert "不可解析" in (first["errorDetail"] or "")
    assert await _candidates(modelingClient) == []

    second = await runOnce(modelingClient, ids["sourceId"])
    assert second["status"] == "SUCCEEDED"
    candidates = await _candidates(modelingClient)
    assert len(candidates) == 1

    runs = (
        await modelingClient.get(f"{PREFIX}/runs", headers=ADMIN)
    ).json()
    assert len(runs) == 2


async def test_model_timeout_records_failed_run_and_retry_does_not_duplicate(
    modelingClient: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """模型超时 ⇒ 落 FAILED 运行（不是成功）；重试后候选只一条。"""
    ids = await seedModelingData(dbSession)
    installFakeModel(monkeypatch, [TimeoutError("model timeout"), candidateJson()])

    first = await runOnce(modelingClient, ids["sourceId"])
    assert first["status"] == "FAILED"
    assert "调用模型失败" in (first["errorDetail"] or "")
    assert first["modelVersion"] == "fake-model"
    assert await _candidates(modelingClient) == []

    second = await runOnce(modelingClient, ids["sourceId"])
    assert second["status"] == "SUCCEEDED"
    candidates = await _candidates(modelingClient)
    assert len(candidates) == 1
    assert candidates[0]["revisionCount"] == 1

    runs = (
        await modelingClient.get(f"{PREFIX}/runs", headers=ADMIN)
    ).json()
    assert [run["status"] for run in runs] == ["SUCCEEDED", "FAILED"]


# ---------------------------------------------------------------------------
# C03 · 同表同文档重复运行不重复；拒绝历史可查
# ---------------------------------------------------------------------------


async def test_rerun_same_table_and_document_does_not_duplicate_candidates(
    modelingClient: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """同表 + 同文档重复运行两次 ⇒ 一条候选、修订递增；驳回历史可查。"""
    ids = await seedModelingData(dbSession)
    await seedDocument(dbSession, "DOC-REPEAT")
    installFakeModel(
        monkeypatch,
        [
            candidateJson(
                sourceRefs=[
                    {"kind": "table", "tableName": "T_PO"},
                    {"kind": "document", "documentId": "DOC-REPEAT", "documentVersion": "v1.0"},
                ]
            )
        ],
    )
    body = {"document_ids": ["DOC-REPEAT"]}

    await runOnce(modelingClient, ids["sourceId"], **body)
    await runOnce(modelingClient, ids["sourceId"], **body)
    candidates = await _candidates(modelingClient)
    assert len(candidates) == 1
    assert candidates[0]["revisionCount"] == 2
    assert len(candidates[0]["sourceRefs"]) == 2

    candidateId = candidates[0]["id"]
    rejected = await modelingClient.post(
        f"{PREFIX}/candidates/{candidateId}/reject",
        json={"note": "与既有类重复"},
        headers=ADMIN,
    )
    assert rejected.status_code == 200
    await runOnce(modelingClient, ids["sourceId"], **body)
    after = await _candidates(modelingClient)
    assert len(after) == 1
    assert after[0]["status"] == "REJECTED"

    events = (
        await modelingClient.get(
            f"{PREFIX}/candidates/{candidateId}/events", headers=ADMIN
        )
    ).json()
    actions = [event["action"] for event in events]
    assert "REJECTED" in actions
    assert "REEXTRACTED" in actions


# ---------------------------------------------------------------------------
# C04 · 关系接 C1 / 规则等 B2 / 对象只入草稿
# ---------------------------------------------------------------------------


async def test_relation_candidate_accepts_with_c1_contract_and_draft_readback(
    modelingClient: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """关系候选 ⇒ C1 语义关系草稿；草稿可回读；生效表（类 / 关系 / 发布）不变。"""
    ids = await seedModelingData(dbSession)
    await seedLiveClass(dbSession, "PurOrder")
    await seedLiveClass(dbSession, "PurOrderItem")
    classesBefore = (
        await dbSession.execute(select(func.count(OntologyClass.id)))
    ).scalar_one()
    installFakeModel(
        monkeypatch,
        [
            candidateJson(
                candidateType="RELATION",
                targetKey="relation:PurOrder#CONTAINS#PurOrderItem",
                payload={
                    "sourceClass": "PurOrder",
                    "targetClass": "PurOrderItem",
                    "relationType": "CONTAINS",
                    "description": "采购订单包含订单明细",
                },
            )
        ],
    )

    await runOnce(modelingClient, ids["sourceId"])
    candidate = (await _candidates(modelingClient))[0]
    accepted = await modelingClient.post(
        f"{PREFIX}/candidates/{candidate['id']}/accept",
        json={"note": "接受关系建议"},
        headers=ADMIN,
    )
    assert accepted.status_code == 200, accepted.text
    draftRef = accepted.json()["draftRef"]
    assert draftRef

    readback = await modelingClient.get(
        f"/api/v1/knowledge-drafts/{draftRef}", headers=ADMIN
    )
    assert readback.status_code == 200, readback.text
    group = readback.json()
    assert group["status"] == "DRAFT"
    item = group["items"][0]
    assert item["kind"] == "SEMANTIC_RELATION"
    assert item["operation"] == "CREATE"
    assert item["payload"] == {
        "sourceClassName": "PurOrder",
        "targetClassName": "PurOrderItem",
        "relationType": "CONTAINS",
        "description": "采购订单包含订单明细",
    }
    # R15.C03：来源只认真实记录（建模候选 draft_ref）⇒ AI_MODELING + candidate:<id>；
    # 且草稿列表可反查到该键（/ontology 草稿管理刷新后可见）。
    assert group["sourceType"] == "AI_MODELING"
    assert group["sourceRef"] == f"candidate:{candidate['id']}"
    listed = await modelingClient.get(
        "/api/v1/knowledge-drafts", headers=ADMIN, params={"limit": 50}
    )
    assert listed.status_code == 200, listed.text
    assert draftRef in {row["draftKey"] for row in listed.json()}

    # 未发布 ⇒ 生效语义关系 / 发布版本 / 类数量都不变。
    assert (
        await dbSession.execute(select(func.count(OntologyRelation.id)))
    ).scalar_one() == 0
    assert (
        await dbSession.execute(select(func.count(SemanticRelease.id)))
    ).scalar_one() == 0
    assert (
        await dbSession.execute(select(func.count(OntologyClass.id)))
    ).scalar_one() == classesBefore


async def test_relation_candidate_without_live_endpoint_is_rejected(
    modelingClient: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """端点类未生效 ⇒ C1 契约拒绝（UNKNOWN_CLASS）；候选保持待处置。"""
    ids = await seedModelingData(dbSession)
    installFakeModel(
        monkeypatch,
        [
            candidateJson(
                candidateType="RELATION",
                targetKey="relation:PurOrder#CONTAINS#PurOrderItem",
                payload={
                    "sourceClass": "PurOrder",
                    "targetClass": "PurOrderItem",
                    "relationType": "CONTAINS",
                },
            )
        ],
    )
    await runOnce(modelingClient, ids["sourceId"])
    candidate = (await _candidates(modelingClient))[0]
    response = await modelingClient.post(
        f"{PREFIX}/candidates/{candidate['id']}/accept", json={}, headers=ADMIN
    )
    assert response.status_code == 422
    assert "UNKNOWN_CLASS" in response.text
    after = (await _candidates(modelingClient))[0]
    assert after["status"] == "PROPOSED"
    drafts = (
        await dbSession.execute(
            select(func.count(KnowledgeDraftChange.id)).where(
                KnowledgeDraftChange.draft_key == f"ont08-{candidate['id']}"
            )
        )
    ).scalar_one()
    assert drafts == 0


async def test_rule_candidate_remains_blocked_pending_b2_review_contract(
    modelingClient: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """规则候选不走普通接受 ⇒ 仍 409，不写本体草稿（提示已改为引导专用动作）。"""
    ids = await seedModelingData(dbSession)
    installFakeModel(
        monkeypatch,
        [
            candidateJson(
                candidateType="RULE",
                targetKey="rule:PUR_DELIVERY_DUE",
                payload={
                    "ruleCode": "PUR_DELIVERY_DUE",
                    "ruleName": "交期逾期判定",
                    "domain": "采购",
                },
            )
        ],
    )
    await runOnce(modelingClient, ids["sourceId"])
    candidate = (await _candidates(modelingClient))[0]
    response = await modelingClient.post(
        f"{PREFIX}/candidates/{candidate['id']}/accept", json={}, headers=ADMIN
    )
    assert response.status_code == 409
    assert "ONT08_EDIT_NOT_DRAFTABLE" in response.text
    assert "RULE" in response.text
    # V1.5.2 R13：旧「B2 审阅契约尚未合入」提示已过期 ⇒ 替换为专用动作引导。
    assert "尚未合入" not in response.text
    assert "转业务规则草稿" in response.text
    assert (
        await dbSession.execute(select(func.count(KnowledgeDraftChange.id)))
    ).scalar_one() == 0


# ---------------------------------------------------------------------------
# C05 · 生成后撤权 ⇒ 候选不可见（API + 服务层表授权）
# ---------------------------------------------------------------------------


async def test_revoked_document_candidate_becomes_invisible_through_api(
    modelingClient: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """生成后文档过期 ⇒ 候选列表 / 详情 / 流水 / 处置全不可见（404）。"""
    ids = await seedModelingData(dbSession)
    doc = await seedDocument(dbSession, "DOC-REVOKE")
    installFakeModel(
        monkeypatch,
        [
            candidateJson(
                sourceRefs=[
                    {"kind": "document", "documentId": "DOC-REVOKE", "documentVersion": "v1.0"}
                ]
            )
        ],
    )
    await runOnce(modelingClient, ids["sourceId"], document_ids=["DOC-REVOKE"])
    candidate = (await _candidates(modelingClient))[0]

    doc.status = "EXPIRED"
    await dbSession.commit()

    assert await _candidates(modelingClient) == []
    detail = await modelingClient.get(
        f"{PREFIX}/candidates/{candidate['id']}", headers=ADMIN
    )
    assert detail.status_code == 404
    events = await modelingClient.get(
        f"{PREFIX}/candidates/{candidate['id']}/events", headers=ADMIN
    )
    assert events.status_code == 404
    decide = await modelingClient.post(
        f"{PREFIX}/candidates/{candidate['id']}/accept", json={}, headers=ADMIN
    )
    assert decide.status_code == 404


async def test_table_revocation_hides_candidate_for_non_admin_actor(
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """撤表权限后 ⇒ 非管理员身份二次授权过滤看不到该候选（真实 PG）。"""
    from app.dependencies import CurrentUser
    from app.domain.enums import GrantSubjectType
    from app.domain.models import DataPermissionGrant
    from app.domain.ontology_modeling_models import ModelingCandidate
    from app.models.rbac import User
    from app.services.data_permission_service import getDataPermissionService
    from app.services.ontology_modeling.modeling_redaction import (
        filterVisibleCandidates,
    )
    from app.services.ontology_modeling.modeling_scope import resolveScope
    from app.services.ontology_modeling.modeling_service import (
        OntologyModelingService,
    )

    ids = await seedModelingData(dbSession)
    getDataPermissionService().clearCache()
    fake = installFakeModel(monkeypatch, [candidateJson()])
    # 直接走服务层跑一次提取（真实 PG 真实行；不另建 app）。
    adminActor = CurrentUser(
        userId="ont08-admin",
        roles=("user", "admin"),
        departments=(),
        dbUserId=ids["userId"],
    )
    scope = await resolveScope(
        dbSession, actor=adminActor, sourceId=ids["sourceId"], tableNames=None
    )
    await OntologyModelingService(llmFactory=lambda _config: fake).extractCandidates(
        dbSession, scope=scope, actor="ont08-admin"
    )
    candidate = (
        await dbSession.execute(select(ModelingCandidate))
    ).scalars().one()

    reader = User(username="ont08-grant-reader", display_name="reader")
    dbSession.add(reader)
    await dbSession.commit()
    await dbSession.refresh(reader)
    grant = DataPermissionGrant(
        subject_type=GrantSubjectType.USER.value,
        subject_id=reader.id,
        datasource_id=ids["datasourceId"],
        table_name="T_PO",
    )
    dbSession.add(grant)
    await dbSession.commit()
    readerActor = CurrentUser(
        userId=reader.username,
        roles=("user",),
        departments=(),
        dbUserId=reader.id,
    )
    getDataPermissionService().clearCache()
    assert [
        row.id
        for row in await filterVisibleCandidates(
            dbSession, candidates=[candidate], actor=readerActor
        )
    ] == [candidate.id]

    await dbSession.delete(grant)
    await dbSession.commit()
    getDataPermissionService().clearCache()
    assert await filterVisibleCandidates(
        dbSession, candidates=[candidate], actor=readerActor
    ) == []
    getDataPermissionService().clearCache()


# ---------------------------------------------------------------------------
# C07 · 权限不足 / 依赖不可用 ⇒ 明确拒绝
# ---------------------------------------------------------------------------


async def test_non_admin_cannot_start_list_or_void(
    modelingClient: AsyncClient,
    dbSession: AsyncSession,
) -> None:
    """普通用户：发起 / 运行列表 / 批量作废一律 403（不扩权）。"""
    ids = await seedModelingData(dbSession)
    started = await modelingClient.post(
        f"{PREFIX}/runs",
        json={"source_id": ids["sourceId"]},
        headers=READER,
    )
    assert started.status_code == 403
    runs = await modelingClient.get(f"{PREFIX}/runs", headers=READER)
    assert runs.status_code == 403
    voided = await modelingClient.post(
        f"{PREFIX}/candidates/void",
        json={"candidate_ids": [1]},
        headers=READER,
    )
    assert voided.status_code == 403


async def test_missing_model_config_is_rejected_and_creates_no_run(
    modelingClient: AsyncClient,
    dbSession: AsyncSession,
) -> None:
    """依赖不可用（无可用模型）⇒ 明确拒绝；不建运行、不把未知当成功。"""
    from app.domain.ontology_modeling_models import ModelingRun

    ids = await seedModelingData(dbSession, withModel=False)
    response = await modelingClient.post(
        f"{PREFIX}/runs",
        json={"source_id": ids["sourceId"]},
        headers=ADMIN,
    )
    assert response.status_code in (400, 503)
    assert "模型" in response.text
    assert (
        await dbSession.execute(select(func.count(ModelingRun.id)))
    ).scalar_one() == 0
    assert await _candidates(modelingClient) == []


# ---------------------------------------------------------------------------
# C03 · 来源负例：版本变更 / 解析失败 / 空文本 / 删除
# ---------------------------------------------------------------------------


async def _seedParseRun(
    dbSession: AsyncSession,
    *,
    versionId: int,
    runNo: int = 1,
    qualityStatus: str = "READY",
    texts: tuple[str, ...] = (),
) -> int:
    """给版本行种一次解析运行（可带文本块）；返回 parse run id。"""
    from app.domain.document_pipeline_models import (
        DocumentBlock,
        DocumentParseRun,
    )

    run = DocumentParseRun(
        version_id=versionId,
        run_no=runNo,
        parser_name="c03-fixture",
        parser_config_hash="0" * 64,
        schema_version=1,
        block_count=len(texts),
        page_count=1,
        quality_status=qualityStatus,
    )
    dbSession.add(run)
    await dbSession.commit()
    await dbSession.refresh(run)
    for order, text in enumerate(texts, start=1):
        dbSession.add(
            DocumentBlock(
                parse_run_id=run.id,
                block_no=order,
                block_id=f"b_{run.id}_{order}",
                block_type="text",
                text=text,
                original_text=text,
            )
        )
    await dbSession.commit()
    return run.id


async def _versionRows(dbSession: AsyncSession, catalogId: int) -> list[Any]:
    from app.domain.document_pipeline_models import DocumentVersion

    return list(
        (
            await dbSession.execute(
                select(DocumentVersion)
                .where(DocumentVersion.catalog_id == catalogId)
                .order_by(DocumentVersion.version_no)
            )
        ).scalars()
    )


async def test_scope_version_bump_uses_published_version_and_changes_scope_key(
    dbSession: AsyncSession,
) -> None:
    """C03 版本变更负例：选**发布指针**指向的版本；换版 ⇒ scope_key 变化（确定性）。"""
    from app.dependencies import CurrentUser
    from app.domain.document_pipeline_models import DocumentVersion
    from app.services.ontology_modeling.modeling_scope import resolveScope

    ids = await seedModelingData(dbSession)
    catalog = await seedDocument(dbSession, "DOC-VERSION", version="v1.0")
    admin = CurrentUser(
        userId="ont08-admin",
        roles=("user", "admin"),
        departments=(),
        dbUserId=ids["userId"],
    )
    before = await resolveScope(
        dbSession, actor=admin, sourceId=ids["sourceId"], documentIds=["DOC-VERSION"]
    )
    assert [doc.version for doc in before.documents] == ["v1.0"]

    v2 = DocumentVersion(
        catalog_id=catalog.id,
        version_no=2,
        version_label="v2.0",
        source_key="DOC-VERSION/v2.0",
        status="PUBLISHED",
    )
    dbSession.add(v2)
    await dbSession.commit()
    await dbSession.refresh(v2)
    catalog.published_version_id = v2.id
    catalog.version = "v2.0"
    await dbSession.commit()

    after = await resolveScope(
        dbSession, actor=admin, sourceId=ids["sourceId"], documentIds=["DOC-VERSION"]
    )
    assert [doc.version for doc in after.documents] == ["v2.0"], (
        "发布指针指向 v2 ⇒ 选 v2（不依赖查询返回顺序）"
    )
    assert after.scope_key != before.scope_key, "换版 ⇒ 口径键变化（旧版候选不冒充新版）"


async def test_scope_excludes_parse_failed_and_empty_text_documents(
    dbSession: AsyncSession,
) -> None:
    """C03 解析失败 / 空文本负例：不合格文档不进建模范围。"""
    from app.dependencies import CurrentUser
    from app.services.ontology_modeling.modeling_scope import resolveScope

    ids = await seedModelingData(dbSession)
    admin = CurrentUser(
        userId="ont08-admin",
        roles=("user", "admin"),
        departments=(),
        dbUserId=ids["userId"],
    )
    catalogs = {
        name: await seedDocument(dbSession, name)
        for name in ("DOC-READY", "DOC-FAILED", "DOC-EMPTY", "DOC-NOBLOCK", "DOC-REGRESS")
    }
    versions = {
        name: (await _versionRows(dbSession, catalog.id))[0]
        for name, catalog in catalogs.items()
    }
    await _seedParseRun(
        dbSession, versionId=versions["DOC-READY"].id, texts=("有效正文",)
    )
    await _seedParseRun(
        dbSession, versionId=versions["DOC-FAILED"].id, qualityStatus="FAILED"
    )
    await _seedParseRun(
        dbSession,
        versionId=versions["DOC-EMPTY"].id,
        texts=("   ", "", "\n\t　"),
    )
    await _seedParseRun(dbSession, versionId=versions["DOC-NOBLOCK"].id, texts=())
    # 旧 run READY 有文本，但**最新** run FAILED ⇒ 以最新为准 ⇒ 排除
    await _seedParseRun(
        dbSession, versionId=versions["DOC-REGRESS"].id, runNo=1, texts=("旧正文",)
    )
    await _seedParseRun(
        dbSession,
        versionId=versions["DOC-REGRESS"].id,
        runNo=2,
        qualityStatus="FAILED",
    )

    scope = await resolveScope(
        dbSession,
        actor=admin,
        sourceId=ids["sourceId"],
        documentIds=list(catalogs),
    )
    assert [doc.document_id for doc in scope.documents] == ["DOC-READY"]


async def test_deleted_document_candidate_is_hidden_through_api(
    modelingClient: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """C03 删除负例：目录行被删 ⇒ 该来源的候选不可见 / 不可处置（404）。"""
    from app.domain.models import DocumentCatalog

    ids = await seedModelingData(dbSession)
    catalog = await seedDocument(dbSession, "DOC-DELETE")
    installFakeModel(
        monkeypatch,
        [
            candidateJson(
                sourceRefs=[
                    {
                        "kind": "document",
                        "documentId": "DOC-DELETE",
                        "documentVersion": "v1.0",
                    }
                ]
            )
        ],
    )
    await runOnce(modelingClient, ids["sourceId"], document_ids=["DOC-DELETE"])
    candidate = (await _candidates(modelingClient))[0]

    versions = await _versionRows(dbSession, catalog.id)
    for version in versions:
        await dbSession.delete(version)
    await dbSession.flush()
    catalogRow = await dbSession.get(DocumentCatalog, catalog.id)
    assert catalogRow is not None
    await dbSession.delete(catalogRow)
    await dbSession.commit()

    assert await _candidates(modelingClient) == []
    detail = await modelingClient.get(
        f"{PREFIX}/candidates/{candidate['id']}", headers=ADMIN
    )
    assert detail.status_code == 404
    decide = await modelingClient.post(
        f"{PREFIX}/candidates/{candidate['id']}/accept", json={}, headers=ADMIN
    )
    assert decide.status_code == 404
