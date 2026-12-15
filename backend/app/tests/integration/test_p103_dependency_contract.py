"""P1-03.T01 集成验证：执行时权限指纹的两段链路（0209）。

**链路拆两段验证**（全链路 chat 测试用假适配器 ⇒ 守卫不跑 ⇒ 无法端到端）：

1. **守卫记录段**：asset 模式判定通过 ⇒ ``policy_decision_recorder`` 留下快照
   （指纹 = ``PermissionDecision.policyVersion``，资产 = 判定通过的引用）；
2. **落库写入段**：``_storeSessionMessages`` 从 ContextVar 读取快照，随
   assistant 行落 ``policy_fingerprint`` / ``policy_version`` / ``policy_assets``。

未知语义：无快照 ⇒ 三列 NULL（存量路径 / 闲聊 / system 域）。

数据源用 **asset 模式**（legacy 无结构化判定 ⇒ 不记录）。真实 PG + 完整守卫链路。
"""

from __future__ import annotations

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import GrantSubjectType
from app.domain.exceptions import TableAccessDenied
from app.domain.models import DataPermissionAssetGrant, SessionMessage, SessionQueryState
from app.infrastructure.request_scope import RequestScope, resetScope, setScope
from app.services.chat_service import ChatService
from app.services.data_access_guard import assertTablesAllowed
from app.services.history_visibility import ISOLATED_HISTORY_CONTENT
from app.services.policy_decision_recorder import (
    PolicyDecisionSnapshot,
    clearPolicyDecision,
    peekPolicyDecision,
    recordPolicyDecision,
)
from app.tests.integration.test_chat_api import _seed
from app.tests.integration.test_p0_01_acceptance import (
    _grantAsset,
    _seedCatalog,
    _unique,
)

pytestmark = pytest.mark.asyncio


async def _setupAssetDatasource(dbSession: AsyncSession) -> tuple[object, object]:
    """asset 模式数据源 + 目录 + 角色全表授权 + 真实用户（dbUserId 非空）。"""
    from app.tests.integration.test_table_acl_end_to_end import _mkUser

    config, ds = await _seed(dbSession)
    ds.table_acl_enabled = True
    ds.table_acl_asset_mode = "asset"
    ds.database_name = "THBI"
    await dbSession.commit()
    await _seedCatalog(
        dbSession,
        datasourceId=ds.id,
        rows=[("ZJTH", "ZJTH", ["PRECEIPT"])],
    )
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("p103-role"))
    assert role is not None
    # asset 模式 ⇒ 授权必须写 DataPermissionAssetGrant（_grant 写的是 legacy 行）
    await _grantAsset(
        dbSession,
        datasourceId=ds.id,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        owner="ZJTH",
        name="PRECEIPT",
        database="THBI",
    )
    await dbSession.commit()
    return user, ds


class TestGuardRecordsSnapshot:
    async def test_allow_leaves_snapshot_with_fingerprint_and_assets(
        self, dbSession: AsyncSession
    ) -> None:
        """asset 判定通过 ⇒ ContextVar 留快照：指纹 16 hex + 引用资产。"""
        clearPolicyDecision()
        user, ds = await _setupAssetDatasource(dbSession)

        token = setScope(
            RequestScope(
                scope_kind="user",
                user_id=user.id,
                role_codes=("member",),
                datasource_id=ds.id,
                application="chat",
                username=user.username,
            )
        )
        try:
            query = await assertTablesAllowed(
                session=dbSession,
                datasourceId=ds.id,
                sql="SELECT ID FROM ZJTH.PRECEIPT",
            )
        finally:
            resetScope(token)

        snapshot = peekPolicyDecision()
        assert snapshot is not None, "判定通过必须留下执行时快照"
        assert snapshot.datasourceId == ds.id
        assert len(snapshot.fingerprint) == 16, "指纹 = SHA-256[:16]"
        assert any(
            "PRECEIPT" in asset for asset in snapshot.assets
        ), f"快照资产应含引用的表：{snapshot.assets}"
        # 返回值契约不受影响（T06 行为不变）
        assert "PRECEIPT" in query.sql.upper()

    async def test_denied_execution_leaves_no_snapshot(
        self, dbSession: AsyncSession
    ) -> None:
        """判定被拒 ⇒ 不留快照（被拒的 SQL 不会产出回答）。"""
        clearPolicyDecision()
        user, ds = await _setupAssetDatasource(dbSession)
        # 收走授权：删掉角色授权行
        await dbSession.execute(
            delete(DataPermissionAssetGrant).where(
                DataPermissionAssetGrant.datasource_id == ds.id
            )
        )
        await dbSession.commit()

        token = setScope(
            RequestScope(
                scope_kind="user",
                user_id=user.id,
                role_codes=("member",),
                datasource_id=ds.id,
                application="chat",
                username=user.username,
            )
        )
        try:
            with pytest.raises(TableAccessDenied):
                await assertTablesAllowed(
                    session=dbSession,
                    datasourceId=ds.id,
                    sql="SELECT ID FROM ZJTH.PRECEIPT",
                )
        finally:
            resetScope(token)

        assert peekPolicyDecision() is None, "拒绝路径不得留快照"


class TestWriterPersistsSnapshot:
    async def test_store_messages_persists_snapshot_columns(
        self, dbSession: AsyncSession
    ) -> None:
        """落库段：ContextVar 有快照 ⇒ assistant 行带三列；user 行不带。"""
        clearPolicyDecision()
        recordPolicyDecision(
            PolicyDecisionSnapshot(
                datasourceId=1,
                fingerprint="3f9a1c2d4e5b6071",
                assets=frozenset({"v1:UNKNOWN:THBI:ZJTH:PRECEIPT"}),
            )
        )

        svc = ChatService()
        await svc._storeSessionMessages(
            dbSession,
            "s-p103-writer",
            question="各供应商的收货数量汇总",
            answer="查询完成",
            sql="SELECT NAME, SUM(QTY) FROM PRECEIPT GROUP BY NAME",
            routing_layer="L1",
        )

        rows = (
            (
                await dbSession.execute(
                    select(SessionMessage)
                    .where(SessionMessage.session_id == "s-p103-writer")
                    .order_by(SessionMessage.id.asc())
                )
            )
            .scalars()
            .all()
        )
        assistantRows = [r for r in rows if r.role == "assistant"]
        assert len(assistantRows) == 1
        target = assistantRows[0]
        assert target.policy_fingerprint == "3f9a1c2d4e5b6071"
        assert target.policy_version is not None, "单调计数随落库读取"
        assert target.policy_assets == ["v1:UNKNOWN:THBI:ZJTH:PRECEIPT"]
        userRows = [r for r in rows if r.role == "user"]
        assert userRows[0].policy_fingerprint is None, "快照描述回答的执行依赖"

    async def test_no_snapshot_means_unknown_columns(
        self, dbSession: AsyncSession
    ) -> None:
        """无快照（存量路径 / 闲聊）⇒ 三列 NULL = 未知语义。"""
        clearPolicyDecision()
        svc = ChatService()
        await svc._storeSessionMessages(
            dbSession,
            "s-p103-writer-unknown",
            question="你好",
            answer="你好，有什么可以帮您？",
            sql=None,
        )

        rows = (
            (
                await dbSession.execute(
                    select(SessionMessage).where(
                        SessionMessage.session_id == "s-p103-writer-unknown"
                    )
                )
            )
            .scalars()
            .all()
        )
        assistantRows = [r for r in rows if r.role == "assistant"]
        assert assistantRows[0].policy_fingerprint is None
        assert assistantRows[0].policy_version is None
        assert assistantRows[0].policy_assets is None


class TestJ03FingerprintNarrowing:
    """J03 消费半边：资产仍被授权但**策略已收窄** ⇒ 旧聚合值隔离。

    场景：执行时全表授权（无行谓词/无脱敏）⇒ 之后给角色授权**加脱敏/行谓词**
    ⇒ 资产仍在授权内（资产级核对通过）⇒ 但**指纹已变** ⇒ 旧结果不得展示。

    指纹来源：借用守卫对同一 SQL 的判定快照（= 当前授权下的真实指纹），
    消息行**手工种入**该指纹（对照）或一个**不存在的旧指纹**（收窄态）。
    """

    async def _currentFingerprintViaGuard(
        self, dbSession: AsyncSession
    ) -> tuple[object, object, str]:
        user, ds = await _setupAssetDatasource(dbSession)
        token = setScope(
            RequestScope(
                scope_kind="user",
                user_id=user.id,
                role_codes=("member",),
                datasource_id=ds.id,
                application="chat",
                username=user.username,
            )
        )
        try:
            await assertTablesAllowed(
                session=dbSession,
                datasourceId=ds.id,
                sql="SELECT ID FROM ZJTH.PRECEIPT",
            )
            fingerprint = peekPolicyDecision().fingerprint
        finally:
            resetScope(token)
        assert fingerprint, "前置：守卫应能算出当前指纹"
        return user, ds, fingerprint

    async def _seedHistoryWithFingerprint(
        self,
        dbSession: AsyncSession,
        *,
        ds,
        user,
        fingerprint: str | None,
        sessionId: str,
    ) -> None:
        from datetime import UTC, datetime

        now = datetime.now(UTC)
        dbSession.add_all([
            SessionMessage(
                session_id=sessionId,
                role="user",
                content="各供应商的收货数量汇总",
                channel="chat",
                user_id=user.username,
                created_time=now,
                updated_time=now,
            ),
            SessionMessage(
                session_id=sessionId,
                role="assistant",
                content="旧聚合值：合计 5000 万",
                sql_generated="SELECT ID FROM ZJTH.PRECEIPT",
                channel="chat",
                user_id=user.username,
                policy_fingerprint=fingerprint,
                policy_version=1,
                policy_assets=["v1:UNKNOWN:THBI:ZJTH:PRECEIPT"],
                created_time=now,
                updated_time=now,
            ),
            SessionQueryState(
                session_id=sessionId,
                datasource_id=ds.id,
                user_id=user.id,
                turn_count=1,
            ),
        ])
        await dbSession.commit()

    async def test_matching_fingerprint_keeps_history_visible(
        self, dbSession: AsyncSession
    ) -> None:
        """对照：指纹与当前授权一致 ⇒ 历史可见（防过度隔离）。"""
        user, ds, fingerprint = await self._currentFingerprintViaGuard(dbSession)
        sessionId = _unique("s-p103-j03-ok")
        await self._seedHistoryWithFingerprint(
            dbSession, ds=ds, user=user,
            fingerprint=fingerprint, sessionId=sessionId,
        )

        from app.dependencies import CurrentUser
        from app.domain.schemas import SessionMessagesResponse
        from app.services.history_visibility import isolateUnverifiableHistory

        currentUser = CurrentUser(
            userId=user.username, roles=(), dbUserId=user.id
        )
        response = SessionMessagesResponse(
            session_id=sessionId,
            messages=[
                await _msgOf(dbSession, sessionId, "assistant"),
            ],
        )
        result = await isolateUnverifiableHistory(
            dbSession, sessionId=sessionId, user=currentUser, response=response
        )
        assert result.messages[0].content == "旧聚合值：合计 5000 万", "指纹一致 ⇒ 可见"

    async def test_changed_fingerprint_isolates_old_aggregate(
        self, dbSession: AsyncSession
    ) -> None:
        """指纹不一致（策略收窄）⇒ 旧聚合值隔离（J03 主体）。"""
        user, ds, _current = await self._currentFingerprintViaGuard(dbSession)
        sessionId = _unique("s-p103-j03-narrowed")
        # 种入一个**不存在于当前授权**的旧指纹（模拟：执行后授权收窄）
        await self._seedHistoryWithFingerprint(
            dbSession, ds=ds, user=user,
            fingerprint="0000000000000000", sessionId=sessionId,
        )

        from app.dependencies import CurrentUser
        from app.domain.schemas import SessionMessagesResponse
        from app.services.history_visibility import isolateUnverifiableHistory

        currentUser = CurrentUser(
            userId=user.username, roles=(), dbUserId=user.id
        )
        response = SessionMessagesResponse(
            session_id=sessionId,
            messages=[
                await _msgOf(dbSession, sessionId, "assistant"),
            ],
        )
        result = await isolateUnverifiableHistory(
            dbSession, sessionId=sessionId, user=currentUser, response=response
        )
        assert ISOLATED_HISTORY_CONTENT in result.messages[0].content, (
            "指纹不一致 ⇒ 旧聚合值必须隔离"
        )


async def _msgOf(dbSession: AsyncSession, sessionId: str, role: str):
    """从 DB 读真实行再转 ChatMessageRead（走 loadFullMessages 同一装配）。"""
    from app.services.session_history_service import SessionHistoryService

    svc = SessionHistoryService()
    response = await svc.loadFullMessages(dbSession, sessionId)
    messages = [m for m in response.messages if m.role == role]
    assert messages, f"应存在 {role} 行"
    return messages[0]


# ---------------------------------------------------------------------------
# P1-03 V1.2：逐步依赖快照（T01/T03/T04/T07 + X01/X02/X03）
# ---------------------------------------------------------------------------

_SQL_A = "SELECT ID FROM ZJTH.PRECEIPT"
_SQL_B = "SELECT ID FROM ZJTH.PSUPPLIER"


async def _setupTwoAssetDatasource(dbSession: AsyncSession):
    """asset 模式数据源：两张表、不同列策略（两步指纹不同）。"""
    from app.domain.enums import GrantSubjectType
    from app.tests.integration.test_chat_api import _seed
    from app.tests.integration.test_p0_01_acceptance import (
        _grantAsset,
        _seedCatalog,
        _unique,
    )
    from app.tests.integration.test_table_acl_end_to_end import _mkUser

    _config, ds = await _seed(dbSession)
    ds.table_acl_enabled = True
    ds.table_acl_asset_mode = "asset"
    ds.database_name = "THBI"
    await dbSession.commit()
    await _seedCatalog(
        dbSession,
        datasourceId=ds.id,
        rows=[("ZJTH", "ZJTH", ["PRECEIPT", "PSUPPLIER"])],
    )
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("p103-step-role"))
    assert role is not None
    await _grantAsset(
        dbSession,
        datasourceId=ds.id,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        owner="ZJTH",
        name="PRECEIPT",
        database="THBI",
        allowedColumns=["ID", "AMOUNT"],
    )
    await _grantAsset(
        dbSession,
        datasourceId=ds.id,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        owner="ZJTH",
        name="PSUPPLIER",
        database="THBI",
        allowedColumns=["ID"],
    )
    return user, ds


async def _guardSnapshot(dbSession: AsyncSession, *, user, ds, sql: str):
    clearPolicyDecision()
    token = setScope(
        RequestScope(
            scope_kind="user",
            user_id=user.id,
            role_codes=("member",),
            datasource_id=ds.id,
            application="chat",
            username=user.username,
        )
    )
    try:
        await assertTablesAllowed(
            session=dbSession, datasourceId=ds.id, sql=sql,
        )
        return peekPolicyDecision()
    finally:
        resetScope(token)
        clearPolicyDecision()


class TestStepDependencySnapshots:
    """两步各自取得正确资产/指纹；同一步重试只留一份；并发不串请求。"""

    async def test_two_steps_record_distinct_dependencies_into_snapshot(
        self, dbSession: AsyncSession
    ) -> None:
        import uuid
        from types import SimpleNamespace

        from app.domain.multi_step_plan import MultiStepPlan, StepPlan, StepResult
        from app.services.chat_helpers import multiStepSummaryPersistFields
        from app.services.policy_decision_recorder import (
            clearPolicyDecision,
            peekStepDecision,
            stepDependencyScope,
        )

        user, ds = await _setupTwoAssetDatasource(dbSession)
        token = setScope(
            RequestScope(
                scope_kind="user",
                user_id=user.id,
                role_codes=("member",),
                datasource_id=ds.id,
                application="chat",
                username=user.username,
            )
        )
        try:
            with stepDependencyScope("step-a"):
                await assertTablesAllowed(
                    session=dbSession, datasourceId=ds.id, sql=_SQL_A
                )
            snapA = peekStepDecision("step-a")
            with stepDependencyScope("step-b"):
                await assertTablesAllowed(
                    session=dbSession, datasourceId=ds.id, sql=_SQL_B
                )
            snapB = peekStepDecision("step-b")
        finally:
            resetScope(token)

        assert snapA is not None and snapB is not None
        assert snapA.fingerprint != snapB.fingerprint, "两步资产/列策略不同 ⇒ 指纹不同"
        assert any("PRECEIPT" in a for a in snapA.assets)
        assert any("PSUPPLIER" in a for a in snapB.assets)
        assert not (snapA.assets & snapB.assets), "两步资产不串"

        plan = MultiStepPlan(
            steps=(
                StepPlan(index=0, description="收货", sub_question="收货?"),
                StepPlan(index=1, description="供应商", sub_question="供应商?"),
                StepPlan(index=2, description="汇总", sub_question="汇总",
                         aggregation_only=True),
            ),
            aggregation_hint="对比",
            original_question="收货和供应商",
        )
        runId = uuid.uuid4()
        rows = {
            0: SimpleNamespace(status="succeeded", id=uuid.uuid4(), sql=_SQL_A),
            1: SimpleNamespace(status="succeeded", id=uuid.uuid4(), sql=_SQL_B),
        }
        completed = [
            StepResult(step_index=0, description="收货", sub_question="收货?", sql=_SQL_A),
            StepResult(step_index=1, description="供应商", sub_question="供应商?", sql=_SQL_B),
        ]
        fields = multiStepSummaryPersistFields(
            plan=plan,
            stepsByIdx=rows,
            completed=completed,
            run=SimpleNamespace(id=runId),
            stepDependencies={0: snapA, 1: snapB},
            policyVersion=42,
        )
        snapshot = fields["steps_snapshot"]
        assert [s["stepIndex"] for s in snapshot] == [0, 1, 2]
        assert snapshot[0]["dependency"]["stepId"] == str(rows[0].id)
        assert snapshot[0]["dependency"]["executionId"] == str(runId)
        assert snapshot[0]["dependency"]["fingerprint"] == snapA.fingerprint
        assert snapshot[1]["dependency"]["fingerprint"] == snapB.fingerprint
        assert snapshot[2]["dependency"] is None, "汇总步无数据依赖"

        # 落库（真实 PG）：steps_snapshot 保存两步各自依赖
        svc = ChatService()
        await svc._storeSessionMessages(
            dbSession,
            "s-p103-two-step",
            question="分步查询",
            answer="汇总完成",
            sql=None,
            routing_layer="L2",
            steps_snapshot=snapshot,
        )
        rows_db = (
            (
                await dbSession.execute(
                    select(SessionMessage)
                    .where(SessionMessage.session_id == "s-p103-two-step")
                    .order_by(SessionMessage.id.asc())
                )
            )
            .scalars()
            .all()
        )
        assistant = [r for r in rows_db if r.role == "assistant"][0]
        stored = assistant.steps_snapshot
        assert stored[0]["dependency"]["fingerprint"] == snapA.fingerprint
        assert stored[1]["dependency"]["fingerprint"] == snapB.fingerprint
        clearPolicyDecision()

    async def test_x02_concurrent_tasks_and_new_execution_isolated(self) -> None:
        import asyncio
        import uuid

        from app.services.execution_recorder import (
            ExecutionSnapshot,
            clearExecution,
            recordExecution,
        )
        from app.services.policy_decision_recorder import (
            clearPolicyDecision,
            peekPolicyDecision,
            peekStepDecisions,
            stepDependencyScope,
        )

        clearPolicyDecision()
        barrier = asyncio.Event()

        async def worker(stepId: str, fingerprint: str):
            with stepDependencyScope(stepId):
                recordPolicyDecision(
                    PolicyDecisionSnapshot(
                        datasourceId=1, fingerprint=fingerprint
                    )
                )
                barrier.set()
                await asyncio.sleep(0)
                return dict(peekStepDecisions())

        t1 = asyncio.create_task(worker("step-1", "aaaa1111"))
        t2 = asyncio.create_task(worker("step-2", "bbbb2222"))
        r1, r2 = await asyncio.gather(t1, t2)
        assert list(r1.keys()) == ["step-1"]
        assert list(r2.keys()) == ["step-2"]
        assert r1["step-1"].fingerprint == "aaaa1111"
        assert r2["step-2"].fingerprint == "bbbb2222"
        assert peekStepDecisions() == {}, "任务内 ContextVar 不回写父上下文"

        # X02：取消后复用 worker 再发新请求 ⇒ 新执行号建立时清掉旧步骤快照
        with stepDependencyScope("stale-step"):
            recordPolicyDecision(
                PolicyDecisionSnapshot(datasourceId=1, fingerprint="stale")
            )
        recordExecution(ExecutionSnapshot(executionId=uuid.uuid4()))
        assert peekStepDecisions() == {}
        assert peekPolicyDecision() is None
        clearExecution()
        clearPolicyDecision()

    async def test_x01_two_step_narrowed_first_step_isolated_whole_answer(
        self, pg_client, dbSession: AsyncSession
    ) -> None:
        import uuid
        from datetime import UTC, datetime

        user, ds = await _setupTwoAssetDatasource(dbSession)
        snapA = await _guardSnapshot(dbSession, user=user, ds=ds, sql=_SQL_A)
        snapB = await _guardSnapshot(dbSession, user=user, ds=ds, sql=_SQL_B)
        assert snapA is not None and snapB is not None
        sessionId = _unique("s-p103-x01")
        now = datetime.now(UTC)
        dbSession.add_all(
            [
                SessionMessage(
                    session_id=sessionId, role="user", content="分步问题",
                    channel="chat", user_id=user.username,
                    created_time=now, updated_time=now,
                ),
                SessionMessage(
                    session_id=sessionId, role="assistant",
                    content="第一步旧聚合值 999；第二步新值 1",
                    sql_generated=None, channel="chat", user_id=user.username,
                    steps_snapshot=[
                        {
                            "stepIndex": 0, "sql": _SQL_A,
                            "dependency": {
                                "contract": "dependency-v1",
                                "stepId": "step-a",
                                "executionId": str(uuid.uuid4()),
                                "datasourceId": ds.id,
                                "fingerprint": "0000000000000000",  # 收窄前旧指纹
                                "policyVersion": 1,
                                "assets": sorted(snapA.assets),
                                "integrity": "complete",
                                "documentVersions": [],
                                "semanticReleaseId": None,
                            },
                        },
                        {
                            "stepIndex": 1, "sql": _SQL_B,
                            "dependency": {
                                "contract": "dependency-v1",
                                "stepId": "step-b",
                                "executionId": str(uuid.uuid4()),
                                "datasourceId": ds.id,
                                "fingerprint": snapB.fingerprint,
                                "policyVersion": 2,
                                "assets": sorted(snapB.assets),
                                "integrity": "complete",
                                "documentVersions": [],
                                "semanticReleaseId": None,
                            },
                        },
                    ],
                    created_time=now, updated_time=now,
                ),
                SessionQueryState(
                    session_id=sessionId, datasource_id=ds.id,
                    user_id=user.id, turn_count=1,
                ),
            ]
        )
        await dbSession.commit()

        resp = await pg_client.get(
            f"/api/v1/sessions/{sessionId}/messages",
            headers={"X-User-Id": user.username},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assistant = [m for m in body["messages"] if m["role"] == "assistant"][0]
        assert assistant["content"] == ISOLATED_HISTORY_CONTENT
        assert assistant["policyStatus"] == "narrowed"

        # 第二步依赖在存储行里仍可识别（步骤不丢失）
        row = (
            await dbSession.execute(
                select(SessionMessage).where(
                    SessionMessage.session_id == sessionId,
                    SessionMessage.role == "assistant",
                )
            )
        ).scalars().one()
        assert [s["dependency"]["stepId"] for s in row.steps_snapshot] == [
            "step-a", "step-b",
        ]

    async def test_x03_mixed_old_and_new_dependency_status_unknown(
        self, pg_client, dbSession: AsyncSession
    ) -> None:
        """旧记录缺失 dependency ⇒ 状态 unknown（不默认有权/complete），可见性沿用资产级。"""
        from datetime import UTC, datetime

        user, ds = await _setupTwoAssetDatasource(dbSession)
        snapB = await _guardSnapshot(dbSession, user=user, ds=ds, sql=_SQL_B)
        sessionId = _unique("s-p103-x03")
        now = datetime.now(UTC)
        dbSession.add_all(
            [
                SessionMessage(
                    session_id=sessionId, role="user", content="分步旧记录",
                    channel="chat", user_id=user.username,
                    created_time=now, updated_time=now,
                ),
                SessionMessage(
                    session_id=sessionId, role="assistant",
                    content="旧步骤 + 新步骤",
                    sql_generated=None, channel="chat", user_id=user.username,
                    steps_snapshot=[
                        {"stepIndex": 0, "sql": _SQL_A},  # 旧：无 dependency
                        {
                            "stepIndex": 1, "sql": _SQL_B,
                            "dependency": {
                                "contract": "dependency-v1", "stepId": "step-b",
                                "executionId": "run-x03",
                                "datasourceId": ds.id,
                                "fingerprint": snapB.fingerprint if snapB else "x",
                                "policyVersion": 1,
                                "assets": [],
                                "integrity": "complete",
                            },
                        },
                    ],
                    created_time=now, updated_time=now,
                ),
                SessionQueryState(
                    session_id=sessionId, datasource_id=ds.id,
                    user_id=user.id, turn_count=1,
                ),
            ]
        )
        await dbSession.commit()
        resp = await pg_client.get(
            f"/api/v1/sessions/{sessionId}/messages",
            headers={"X-User-Id": user.username},
        )
        assert resp.status_code == 200, resp.text
        assistant = [m for m in resp.json()["messages"] if m["role"] == "assistant"][0]
        assert assistant["policyStatus"] == "unknown", "缺失依赖不得标记 complete"
        assert "旧步骤 + 新步骤" in assistant["content"]
