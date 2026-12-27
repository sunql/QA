"""ONT-08 · AI 辅助本体建模：**候选提取 → 审核 → 采纳进草稿**端到端链路。

覆盖的验收编号
--------------
===========  ==================================================================
C01         授权范围内提取候选；每条带**四件套溯源**（来源 / 理由 / 冲突 / 相似对象）
C02         **无来源不得自动采纳**；**脚本 / 越界候选**标无效
C03         **重复运行不制造同版重复候选**；**保留拒绝历史**（驳回后不复活）
C04         **人工接受只生成草稿**（INT-02）⇒ **生效本体一个字都不变**
C06         效果基线：推荐 / 正确 / 遗漏 / 误判 / 采纳率 / 耗时（**数字可复算**）

⚠️ 全部走真实 PostgreSQL（``app/tests/integration/conftest.py`` 的 ``client`` /
``dbSession`` 夹具）⇒ 每个用例 TRUNCATE 全库，互不依赖顺序。

⚠️ **本文件属 ``integration/``** ⇒ 合并后**需重算 CI 基线**（分片按排序后
下标 mod 4 切）⇒ 归档里已登记，交 B 线 INT-08 统一核对。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import AsyncIterator
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.knowledge_draft_models import KnowledgeDraftChange
from app.domain.models import OntologyClass

pytestmark = pytest.mark.asyncio

#: **非管理员**（普通用户）⇒ 读候选 / 处置候选都必须被拒。
_READER = {
    "X-User-Id": "ont08-reader",
    "X-User-Roles": "user",
    "X-User-Departments": "dept-a",
}

#: 建模端点前缀。
_PREFIX = "/api/v1/ontology-modeling"


# ---------------------------------------------------------------------------
# 夹具
# ---------------------------------------------------------------------------


def _buildApp() -> Any:
    from app.infrastructure import database as dbModule
    from app.tests._testapp import buildTestApp

    return buildTestApp(dbModule.getSessionFactory())


@pytest.fixture()
async def modelingClient(
    monkeypatch: pytest.MonkeyPatch,
    client: AsyncClient,
) -> AsyncIterator[AsyncClient]:
    """建模 + 草稿开关**打开**的测试客户端（路由注册在建 app 时判定）。

    ⚠️ **依赖 ``client``**：``client`` 夹具负责清库 + **替换全局会话工厂**
    ⇒ 本夹具建 app 时拿到的必须是**真实 PG 的工厂**（``buildTestApp`` 会把
    ``getDb`` 覆盖成传入的工厂 ⇒ 传错就连错库）。
    """
    monkeypatch.setenv("ENABLE_ONTOLOGY_MODELING", "true")
    monkeypatch.setenv("ENABLE_KNOWLEDGE_DRAFT", "true")
    getSettings.cache_clear()
    app = _buildApp()
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        yield ac
    getSettings.cache_clear()


class _FakeResponse:
    """模型回复替身（只带计量字段 ⇒ 计量链可验）。"""

    def __init__(self, content: str) -> None:
        self.content = content
        self.modelName = "fake-model"
        self.promptTokens = 120
        self.completionTokens = 45
        self.totalTokens = 165
        self.cachedTokens = None


class _FakeClient:
    """模型客户端替身（**不连真实模型** ⇒ 用例可离线跑）。"""

    def __init__(self, replies: list[str]) -> None:
        self._replies = list(replies)
        self.calls: list[list[Any]] = []

    async def complete(self, messages: list[Any], **_: Any) -> _FakeResponse:
        self.calls.append(list(messages))
        content = (
            self._replies.pop(0)
            if len(self._replies) > 1
            else (self._replies[0] if self._replies else "{}")
        )
        return _FakeResponse(content)


def _installFakeModel(
    monkeypatch: pytest.MonkeyPatch, replies: list[str]
) -> _FakeClient:
    """把建模服务换成**假模型**（只换工厂 ⇒ 生产链路照走）。"""
    from app.api.v1 import ontology_modeling as apiModule
    from app.services.ontology_modeling.modeling_service import OntologyModelingService

    fake = _FakeClient(replies)
    monkeypatch.setattr(
        apiModule,
        "_modelingService",
        OntologyModelingService(llmFactory=lambda _config: fake),
    )
    return fake


async def _seed(
    session: AsyncSession,
    *,
    tables: list[dict[str, Any]] | None = None,
    adminUsername: str = "ont08-admin",
) -> dict[str, int]:
    """种：管理员账号 + 数据源 + 发现源 + 元数据快照 + 模型配置。"""
    from app.domain.discovery_models import DiscoverySource, MetadataSnapshot
    from app.domain.models import DataSource, LlmConfig
    from app.models.rbac import Role, User, UserRole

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

    snapshot = MetadataSnapshot(
        source_id=source.id,
        schema_hash=hashlib.sha256(b"ont08").hexdigest(),
        snapshot_json={
            "schemaVersion": "v2",
            "tables": tables
            if tables is not None
            else [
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
            ],
        },
        table_count=1,
        column_count=2,
    )
    session.add(snapshot)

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


_ADMIN = {"X-User-Id": "ont08-admin"}


def _candidateJson(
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
    """造一条模型回复里的候选（**JSON 字符串**）。"""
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


async def _runOnce(
    client: AsyncClient, sourceId: int, *, headers: dict[str, str] | None = None
) -> Any:
    response = await client.post(
        f"{_PREFIX}/runs",
        json={"source_id": sourceId},
        headers=headers or _ADMIN,
    )
    assert response.status_code == 201, response.text
    return response.json()


# ---------------------------------------------------------------------------
# C01 · 提取 + 四件套溯源
# ---------------------------------------------------------------------------


async def test_run_extracts_candidates_with_four_part_provenance(
    modelingClient: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """提取 ⇒ 候选带**来源 / 理由 / 冲突 / 相似对象**；运行记录**计量**。"""
    ids = await _seed(dbSession)
    _installFakeModel(
        monkeypatch,
        [
            _candidateJson(
                conflicts=[{"code": "SIMILAR_EXISTS", "message": "同名类可能已存在"}],
                similarObjects=[{"objectKey": "class:PurOrderOld", "name": "旧订单"}],
            )
        ],
    )

    run = await _runOnce(modelingClient, ids["sourceId"])
    assert run["status"] == "SUCCEEDED"
    assert run["promptTokens"] == 120
    assert run["completionTokens"] == 45
    assert run["cost"] > 0
    assert run["elapsedMs"] >= 0
    assert run["tableNames"] == ["T_PO"]

    candidates = (
        await modelingClient.get(f"{_PREFIX}/candidates", headers=_ADMIN)
    ).json()
    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate["sourceRefs"][0]["tableName"] == "T_PO"
    assert candidate["reason"]
    assert candidate["conflicts"][0]["code"] == "SIMILAR_EXISTS"
    assert candidate["similarObjects"][0]["objectKey"] == "class:PurOrderOld"
    assert candidate["status"] == "PROPOSED"


async def test_run_honours_requested_table_list(
    modelingClient: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """显式点名要建模的表 ⇒ **只建模这些表**（其余表不入范围）。"""
    ids = await _seed(
        dbSession,
        tables=[
            {"tableName": "T_PO", "columns": [{"columnName": "PO_NO"}]},
            {"tableName": "T_SECRET", "columns": [{"columnName": "X"}]},
        ],
    )
    _installFakeModel(monkeypatch, [_candidateJson()])

    response = await modelingClient.post(
        f"{_PREFIX}/runs",
        json={"source_id": ids["sourceId"], "table_names": ["T_PO"]},
        headers=_ADMIN,
    )
    assert response.status_code == 201
    assert response.json()["tableNames"] == ["T_PO"]


async def test_scope_excludes_tables_the_actor_cannot_access(
    dbSession: AsyncSession,
) -> None:
    """**无权表的表名本身不出现**（连名字都不泄露）。

    ⚠️ 为什么这一条**不**走 HTTP：建模写面是 **admin-only**（治理写动作），
    而 admin 在数据权限侧是**全表旁路** ⇒ 表授权闸门在 HTTP 层**无法**被
    触发。闸门本身落在「解析授权范围」这一步 ⇒ 这里直接对**真实 PG**
    调该步骤（**不**用 sqlite 内存库，授权行 / 快照都是真表真行）。
    """
    from app.domain.enums import GrantSubjectType
    from app.domain.models import DataPermissionGrant
    from app.dependencies import CurrentUser
    from app.models.rbac import Role, User, UserRole
    from app.services.ontology_modeling.modeling_scope import resolveScope

    ids = await _seed(
        dbSession,
        tables=[
            {"tableName": "T_PO", "columns": [{"columnName": "PO_NO"}]},
            {"tableName": "T_SECRET", "columns": [{"columnName": "X"}]},
        ],
    )
    # **非 admin** 账号（admin 在数据权限侧是全表旁路 ⇒ 测不出授权闸门）。
    readerRole = (
        await dbSession.execute(select(Role).where(Role.code == "user"))
    ).scalar_one_or_none()
    if readerRole is None:
        readerRole = Role(code="user", name="user")
        dbSession.add(readerRole)
        await dbSession.flush()
    reader = User(username="ont08-grant-reader", display_name="ont08-grant-reader")
    dbSession.add(reader)
    await dbSession.flush()
    dbSession.add(UserRole(user_id=reader.id, role_id=readerRole.id))
    # 只给 reader 授 T_PO 一张表（``T_SECRET`` 不授权）。
    dbSession.add(
        DataPermissionGrant(
            subject_type=GrantSubjectType.USER.value,
            subject_id=reader.id,
            datasource_id=ids["datasourceId"],
            table_name="T_PO",
        )
    )
    await dbSession.commit()

    actor = CurrentUser(
        userId=reader.username,
        roles=("user",),
        departments=(),
        dbUserId=reader.id,
    )
    scope = await resolveScope(
        dbSession, actor=actor, sourceId=ids["sourceId"], tableNames=None
    )
    assert [table.table_name for table in scope.tables] == ["T_PO"]
    # 无权表的表名**连名字都不进**范围（⇒ 不会进 prompt、不会进候选）。
    assert "T_SECRET" not in json.dumps(scope.asFacts(), ensure_ascii=False)


# ---------------------------------------------------------------------------
# C02 · 无来源不得采纳 / 脚本候选作废
# ---------------------------------------------------------------------------


async def test_candidate_without_source_cannot_be_accepted(
    modelingClient: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**无来源候选**标无效 ⇒ 采纳被拒（409）。"""
    ids = await _seed(dbSession)
    _installFakeModel(
        monkeypatch, [_candidateJson(sourceRefs=[], reason="看起来像订单表")]
    )

    await _runOnce(modelingClient, ids["sourceId"])
    candidates = (
        await modelingClient.get(f"{_PREFIX}/candidates", headers=_ADMIN)
    ).json()
    assert len(candidates) == 1
    assert candidates[0]["status"] == "INVALID"

    response = await modelingClient.post(
        f"{_PREFIX}/candidates/{candidates[0]['id']}/accept",
        json={},
        headers=_ADMIN,
    )
    assert response.status_code == 409
    assert "来源" in response.text


async def test_term_candidate_mapping_to_not_yet_live_class_defers_binding(
    modelingClient: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """术语候选映射到**本次建模新提出、尚未发布**的类 ⇒ 采纳**成功**（映射延后）。

    ⚠ 回归（2026-12-26 用户实测）：术语候选映射到 ``CostReduceMonthly``
    （同批次 OBJECT 候选才刚提出、只落草稿未发布）⇒ 术语字典服务按「类必须存活」
    校验 ⇒ 422「术语映射的本体类不存在」⇒ **词条永远收不进来**。

    ⇒ 建模场景下**延后绑定**：词条进待审队列（PENDING_REVIEW ⇒ 不进 prompt），
    事件备注写明「映射未绑定、待类发布后补」⇒ 用户看得见，不是静默降级。
    """
    ids = await _seed(dbSession)
    _installFakeModel(
        monkeypatch,
        [
            _candidateJson(
                candidateType="TERM",
                targetKey="term:成本降低金额",
                payload={
                    "term": "成本降低金额",
                    "definition": "结算期形成的成本降低金额。",
                    "mappedClassName": "CostReduceMonthly",
                    "mappedPropertyName": "COST_REDUCE_AMT",
                },
                reason="术语映射到成本降低汇总表",
            )
        ],
    )

    await _runOnce(modelingClient, ids["sourceId"])
    candidates = (
        await modelingClient.get(f"{_PREFIX}/candidates", headers=_ADMIN)
    ).json()
    assert len(candidates) == 1
    assert candidates[0]["status"] == "PROPOSED"

    response = await modelingClient.post(
        f"{_PREFIX}/candidates/{candidates[0]['id']}/accept",
        json={},
        headers=_ADMIN,
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "ACCEPTED"

    # 事件流水必须写明「映射未绑定」⇒ 用户看得见这次取舍
    events = (
        await modelingClient.get(
            f"{_PREFIX}/candidates/{candidates[0]['id']}/events", headers=_ADMIN
        )
    ).json()
    assert events, events
    notes = " ".join(str(item.get("note") or "") for item in events)
    assert "映射未绑定" in notes, notes
    assert "CostReduceMonthly" in notes, notes


async def test_script_payload_candidate_is_invalid_and_never_executed(
    modelingClient: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """模型返回**脚本** ⇒ 整条无效 ⇒ 采纳被拒、绝不执行。"""
    ids = await _seed(dbSession)
    _installFakeModel(
        monkeypatch,
        [
            _candidateJson(
                payload={"className": "PurOrder", "description": "```sql\\nDROP TABLE x```"}
            )
        ],
    )

    await _runOnce(modelingClient, ids["sourceId"])
    candidates = (
        await modelingClient.get(f"{_PREFIX}/candidates", headers=_ADMIN)
    ).json()
    assert candidates[0]["status"] == "INVALID"
    assert "脚本" in (candidates[0]["invalidReason"] or "")

    response = await modelingClient.post(
        f"{_PREFIX}/candidates/{candidates[0]['id']}/accept",
        json={},
        headers=_ADMIN,
    )
    assert response.status_code == 409


# ---------------------------------------------------------------------------
# C03 · 幂等 + 拒绝历史
# ---------------------------------------------------------------------------


async def test_rerun_same_scope_does_not_duplicate_candidates(
    modelingClient: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**重复运行不制造同版重复候选**（只刷新 + 递增修订号）。"""
    ids = await _seed(dbSession)
    _installFakeModel(monkeypatch, [_candidateJson()])

    await _runOnce(modelingClient, ids["sourceId"])
    first = (
        await modelingClient.get(f"{_PREFIX}/candidates", headers=_ADMIN)
    ).json()
    assert len(first) == 1

    await _runOnce(modelingClient, ids["sourceId"])
    second = (
        await modelingClient.get(f"{_PREFIX}/candidates", headers=_ADMIN)
    ).json()
    assert len(second) == 1  # **没有多出一条**
    assert second[0]["id"] == first[0]["id"]
    assert second[0]["revisionCount"] == 2


async def test_reject_keeps_history_and_reextract_does_not_revive(
    modelingClient: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """驳回 ⇒ **保留历史**；再提取 ⇒ **不复活**（内容冻结）。"""
    ids = await _seed(dbSession)
    _installFakeModel(monkeypatch, [_candidateJson()])

    await _runOnce(modelingClient, ids["sourceId"])
    candidate = (
        await modelingClient.get(f"{_PREFIX}/candidates", headers=_ADMIN)
    ).json()[0]

    rejected = await modelingClient.post(
        f"{_PREFIX}/candidates/{candidate['id']}/reject",
        json={"note": "与既有类重复"},
        headers=_ADMIN,
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "REJECTED"

    await _runOnce(modelingClient, ids["sourceId"])
    after = (
        await modelingClient.get(f"{_PREFIX}/candidates", headers=_ADMIN)
    ).json()
    assert len(after) == 1
    assert after[0]["status"] == "REJECTED"  # **没有被复活**

    events = (
        await modelingClient.get(
            f"{_PREFIX}/candidates/{candidate['id']}/events", headers=_ADMIN
        )
    ).json()
    actions = [event["action"] for event in events]
    assert "REJECTED" in actions
    assert "REEXTRACTED" in actions


async def test_decided_candidate_cannot_be_decided_twice(
    modelingClient: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """已决候选 ⇒ 拒绝二次处置（不覆盖人工决定）。"""
    ids = await _seed(dbSession)
    _installFakeModel(monkeypatch, [_candidateJson()])

    await _runOnce(modelingClient, ids["sourceId"])
    candidate = (
        await modelingClient.get(f"{_PREFIX}/candidates", headers=_ADMIN)
    ).json()[0]
    await modelingClient.post(
        f"{_PREFIX}/candidates/{candidate['id']}/reject", json={}, headers=_ADMIN
    )
    again = await modelingClient.post(
        f"{_PREFIX}/candidates/{candidate['id']}/accept", json={}, headers=_ADMIN
    )
    assert again.status_code == 409


# ---------------------------------------------------------------------------
# C04 · 接受只生成草稿（生效版不变）
# ---------------------------------------------------------------------------


async def test_accept_creates_draft_and_leaves_effective_ontology_unchanged(
    modelingClient: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """接受 ⇒ **只落 INT-02 草稿**；``ontology_class`` **一行都不多**。"""
    ids = await _seed(dbSession)
    _installFakeModel(monkeypatch, [_candidateJson()])

    await _runOnce(modelingClient, ids["sourceId"])
    candidate = (
        await modelingClient.get(f"{_PREFIX}/candidates", headers=_ADMIN)
    ).json()[0]

    before = (await dbSession.execute(select(func.count(OntologyClass.id)))).scalar_one()

    accepted = await modelingClient.post(
        f"{_PREFIX}/candidates/{candidate['id']}/accept",
        json={"note": "接受建模建议"},
        headers=_ADMIN,
    )
    assert accepted.status_code == 200
    body = accepted.json()
    assert body["status"] == "ACCEPTED"
    assert body["draftRef"]  # 草稿号

    drafts = (
        (
            await dbSession.execute(
                select(KnowledgeDraftChange).where(
                    KnowledgeDraftChange.draft_key == body["draftRef"]
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(drafts) == 1
    assert drafts[0].target_kind == "CLASS"
    assert drafts[0].operation == "CREATE"
    assert drafts[0].status == "DRAFT"
    assert drafts[0].payload["className"] == "PurOrder"

    after = (await dbSession.execute(select(func.count(OntologyClass.id)))).scalar_one()
    assert after == before  # **生效本体一字未变**


async def test_modify_accepts_patched_payload_into_draft(
    modelingClient: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """修改 ⇒ 落**修改稿**的草稿（仍只生成草稿）。"""
    ids = await _seed(dbSession)
    _installFakeModel(monkeypatch, [_candidateJson()])

    await _runOnce(modelingClient, ids["sourceId"])
    candidate = (
        await modelingClient.get(f"{_PREFIX}/candidates", headers=_ADMIN)
    ).json()[0]

    modified = await modelingClient.post(
        f"{_PREFIX}/candidates/{candidate['id']}/modify",
        json={"payload_patch": {"classAlias": "采购订单（修订）"}},
        headers=_ADMIN,
    )
    assert modified.status_code == 200
    assert modified.json()["status"] == "MODIFIED"

    draft = (
        await dbSession.execute(
            select(KnowledgeDraftChange).where(
                KnowledgeDraftChange.draft_key == modified.json()["draftRef"]
            )
        )
    ).scalar_one()
    assert draft.payload["classAlias"] == "采购订单（修订）"


async def test_merge_records_target_without_creating_draft(
    modelingClient: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """合并 ⇒ 记录并入目标键，**不新增草稿**（重复对象 ⇒ 合并而非新建）。"""
    ids = await _seed(dbSession)
    _installFakeModel(monkeypatch, [_candidateJson()])

    await _runOnce(modelingClient, ids["sourceId"])
    candidate = (
        await modelingClient.get(f"{_PREFIX}/candidates", headers=_ADMIN)
    ).json()[0]

    merged = await modelingClient.post(
        f"{_PREFIX}/candidates/{candidate['id']}/merge",
        json={"merged_into_key": "class:PurOrderExisting"},
        headers=_ADMIN,
    )
    assert merged.status_code == 200
    assert merged.json()["status"] == "MERGED"

    after = (
        await modelingClient.get(f"{_PREFIX}/candidates/{candidate['id']}", headers=_ADMIN)
    ).json()
    assert after["mergedInto"] == "class:PurOrderExisting"


async def test_relation_candidate_creates_semantic_relation_draft(
    modelingClient: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """关系候选 ⇒ 接 C1 的 ``SEMANTIC_RELATION`` 草稿（**生效表不变**）。

    V1.5.2：C1 草稿类型已覆盖语义关系 ⇒ 按 ``draft-contract.json`` 的
    ``C4_ONT-08_modeling.RELATION_candidate`` 映射（端点类须已生效）。
    """
    from app.domain.models import OntologyRelation

    ids = await _seed(dbSession)
    for name in ("PurOrder", "PurOrderItem"):
        dbSession.add(
            OntologyClass(
                class_name=name,
                class_alias=name,
                source_table=name.upper(),
                object_type="Master",
                created_by="ont08-admin",
                version=1,
            )
        )
    await dbSession.commit()

    _installFakeModel(
        monkeypatch,
        [
            _candidateJson(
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

    await _runOnce(modelingClient, ids["sourceId"])
    candidate = (
        await modelingClient.get(f"{_PREFIX}/candidates", headers=_ADMIN)
    ).json()[0]
    assert candidate["candidateType"] == "RELATION"

    response = await modelingClient.post(
        f"{_PREFIX}/candidates/{candidate['id']}/accept", json={}, headers=_ADMIN
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "ACCEPTED"
    assert body["draftRef"] == f"ont08-{candidate['id']}"

    draft = (
        await dbSession.execute(
            select(KnowledgeDraftChange).where(
                KnowledgeDraftChange.draft_key == body["draftRef"]
            )
        )
    ).scalar_one()
    assert draft.target_kind == "SEMANTIC_RELATION"
    assert draft.operation == "CREATE"
    assert draft.payload == {
        "sourceClassName": "PurOrder",
        "targetClassName": "PurOrderItem",
        "relationType": "CONTAINS",
        "description": "采购订单包含订单明细",
    }
    assert draft.status == "DRAFT"

    # **生效语义关系表一字未变**（草稿不发布 ⇒ 不落 ontology_relation）。
    relations = (
        await dbSession.execute(select(func.count(OntologyRelation.id)))
    ).scalar_one()
    assert relations == 0


async def test_rule_candidate_is_not_draftable(
    modelingClient: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**规则候选交 RULE-01 审阅** ⇒ 本包不落草稿、不自行发布（409）。

    V1.5.2：B2（RULE-01）审阅契约未合入主线前保持 409（不静默降级）。
    """
    ids = await _seed(dbSession)
    _installFakeModel(
        monkeypatch,
        [
            _candidateJson(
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

    await _runOnce(modelingClient, ids["sourceId"])
    candidate = (
        await modelingClient.get(f"{_PREFIX}/candidates", headers=_ADMIN)
    ).json()[0]
    response = await modelingClient.post(
        f"{_PREFIX}/candidates/{candidate['id']}/accept", json={}, headers=_ADMIN
    )
    assert response.status_code == 409
    assert "ONT08_EDIT_NOT_DRAFTABLE" in response.text


# ---------------------------------------------------------------------------
# 权限 · 读面也限 admin
# ---------------------------------------------------------------------------


async def test_non_admin_can_neither_read_nor_decide_candidates(
    modelingClient: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """普通用户**读不到**候选、**处置不了**候选（未确认候选不得当结论）。"""
    ids = await _seed(dbSession)
    _installFakeModel(monkeypatch, [_candidateJson()])
    await _runOnce(modelingClient, ids["sourceId"])

    listed = await modelingClient.get(f"{_PREFIX}/candidates", headers=_READER)
    assert listed.status_code == 403

    candidate = (
        await modelingClient.get(f"{_PREFIX}/candidates", headers=_ADMIN)
    ).json()[0]
    decided = await modelingClient.post(
        f"{_PREFIX}/candidates/{candidate['id']}/accept",
        json={},
        headers=_READER,
    )
    assert decided.status_code == 403


# ---------------------------------------------------------------------------
# C06 · 效果基线（数字可复算）
# ---------------------------------------------------------------------------


async def test_baseline_reports_reproducible_numbers(
    modelingClient: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """基线端点 ⇒ 推荐 / 正确 / 遗漏 / 误判 / 采纳率 / 耗时**可复算**。"""
    ids = await _seed(dbSession)
    _installFakeModel(
        monkeypatch,
        [
            json.dumps(
                {
                    # ⚠️ 键口径以**真值集**为准（`modeling_truth.PROCUREMENT_TRUTH`，
                    # 其注释明确「类名取英文惯用写法 PurchaseOrder / PurchaseOrderItem /
                    # Supplier」且「模型不得改写本清单」）⇒ 候选必须用同一套键，
                    # 否则 `totalCorrect = len(truthKeys & candidateKeys)` 恒为 0。
                    "candidates": [
                        json.loads(
                            _candidateJson(
                                targetKey="class:PurchaseOrder",
                                payload={"className": "PurchaseOrder"},
                            )
                        )["candidates"][0],
                        json.loads(
                            _candidateJson(
                                targetKey="class:PurchaseOrderItem",
                                payload={"className": "PurchaseOrderItem"},
                            )
                        )["candidates"][0],
                    ]
                },
                ensure_ascii=False,
            )
        ],
    )

    await _runOnce(modelingClient, ids["sourceId"])
    candidates = (
        await modelingClient.get(f"{_PREFIX}/candidates", headers=_ADMIN)
    ).json()
    # 处置一条（采纳）⇒ 采纳率分母 = 已决数 = 1
    await modelingClient.post(
        f"{_PREFIX}/candidates/{candidates[0]['id']}/accept",
        json={},
        headers=_ADMIN,
    )

    baseline = (
        await modelingClient.get(f"{_PREFIX}/baseline", headers=_ADMIN)
    ).json()
    assert baseline["truthVersion"] == "proc-truth-v1"
    assert baseline["scopeNote"]
    assert baseline["totalRecommended"] == 2
    # 真值含 class:PurchaseOrder 与 class:PurchaseOrderItem ⇒ 两条都命中
    assert baseline["totalCorrect"] == 2
    assert baseline["totalFalsePositive"] == 0
    assert baseline["totalMissed"] >= 0
    assert baseline["decided"] == 1
    assert baseline["adopted"] == 1
    assert baseline["adoptionRate"] == pytest.approx(1.0)
    assert baseline["elapsedMs"] >= 0

    byType = {item["candidateType"]: item for item in baseline["byType"]}
    assert byType["OBJECT"]["correct"] == 2
    assert byType["OBJECT"]["missed"] == 1  # 真值里的 class:PurSupplier 没被推荐


async def test_baseline_is_null_adoption_rate_when_nothing_decided(
    modelingClient: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """无人评审 ⇒ 采纳率**未知**（``null``）而不是 0。"""
    ids = await _seed(dbSession)
    _installFakeModel(monkeypatch, [_candidateJson()])
    await _runOnce(modelingClient, ids["sourceId"])

    baseline = (
        await modelingClient.get(f"{_PREFIX}/baseline", headers=_ADMIN)
    ).json()
    assert baseline["decided"] == 0
    assert baseline["adoptionRate"] is None
    assert baseline["totalRecommended"] == 1
