"""P1-03.T04 记录事实：执行号写入链集成验证。

任务书 T04：

> 在实际执行时写依赖快照；数字关联执行记录和指标版本，制度判断关联条款与生效期。
> 本体和工具记录发布号或调用版本，不记录明文密钥或原始敏感结果。
> 完成判据　一个结论可多证据，一条证据可供多个结论，伪造或未知引用不可绑定。

本批（T04 的**执行号半边**）交付的是「数字 ↔ 执行记录」的连接：

| 落点 | 时机 | 断言 |
|---|---|---|
| ``evidence.execution_id`` | 查询成功后（执行时） | 证据行带上执行号 |
| ``session_message.execution_id`` | 轮次末（消息落库） | assistant 行带上**同一个**执行号 |
| ``session_query_state.last_execution_id`` | 会话状态落库 | 续问侧能拿到上一轮的执行号与指纹 |

未绑定 ⇒ 执行号 NULL = **未知**（与 T02 的状态口径一致：不因缺列而误判）。
真实 PostgreSQL。
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import SessionMessage, SessionQueryState
from app.domain.wiki_models import Evidence
from app.services.chat_service import ChatService
from app.services.execution_recorder import (
    ExecutionSnapshot,
    clearExecution,
    peekExecution,
    recordExecution,
)
from app.services.policy_decision_recorder import (
    PolicyDecisionSnapshot,
    clearPolicyDecision,
    recordPolicyDecision,
)


@pytest.fixture(autouse=True)
def _clearRecorders() -> None:
    """每个用例从「无执行号」开始（ContextVar 跨用例会串）。"""
    clearExecution()
    clearPolicyDecision()
    yield
    clearExecution()
    clearPolicyDecision()


class TestExecutionRecorder:
    """载体语义：登记 / 读取 / 清空 / 覆盖。"""

    def test_record_then_peek(self) -> None:
        executionId = uuid.uuid4()
        recordExecution(
            ExecutionSnapshot(executionId=executionId, datasourceId=7)
        )
        snapshot = peekExecution()
        assert snapshot is not None
        assert snapshot.executionId == executionId
        assert snapshot.datasourceId == 7

    def test_clear_resets(self) -> None:
        recordExecution(ExecutionSnapshot(executionId=uuid.uuid4()))
        clearExecution()
        assert peekExecution() is None

    def test_later_record_overwrites(self) -> None:
        """覆盖式：后一次执行覆盖前一次（单步一轮一次查询；多步由编排层先落 run id）。"""
        first = uuid.uuid4()
        second = uuid.uuid4()
        recordExecution(ExecutionSnapshot(executionId=first))
        recordExecution(ExecutionSnapshot(executionId=second))
        snapshot = peekExecution()
        assert snapshot is not None
        assert snapshot.executionId == second


@pytest.mark.asyncio
class TestMessageRowCarriesExecutionId:
    """assistant 行带执行号；user 行不带；无执行 ⇒ NULL（未知）。"""

    async def test_assistant_row_carries_execution_id(
        self, dbSession: AsyncSession
    ) -> None:
        executionId = uuid.uuid4()
        recordExecution(ExecutionSnapshot(executionId=executionId, datasourceId=1))

        svc = ChatService()
        await svc._storeSessionMessages(
            dbSession,
            "s-p103-t04-msg",
            question="各供应商的收货数量汇总",
            answer="查询完成",
            sql="SELECT NAME, SUM(QTY) FROM PRECEIPT GROUP BY NAME",
            routing_layer="L1",
        )

        rows = (
            (
                await dbSession.execute(
                    select(SessionMessage)
                    .where(SessionMessage.session_id == "s-p103-t04-msg")
                    .order_by(SessionMessage.id.asc())
                )
            )
            .scalars()
            .all()
        )
        assistantRows = [r for r in rows if r.role == "assistant"]
        assert len(assistantRows) == 1
        assert assistantRows[0].execution_id == executionId
        userRows = [r for r in rows if r.role == "user"]
        assert userRows[0].execution_id is None, "执行号描述回答的执行依赖"

    async def test_no_execution_means_unknown(
        self, dbSession: AsyncSession
    ) -> None:
        """无执行（闲聊 / 存量路径）⇒ 执行号 NULL = 未知语义。"""
        svc = ChatService()
        await svc._storeSessionMessages(
            dbSession,
            "s-p103-t04-msg-unknown",
            question="你好",
            answer="你好，有什么可以帮您？",
            sql=None,
        )

        rows = (
            (
                await dbSession.execute(
                    select(SessionMessage).where(
                        SessionMessage.session_id == "s-p103-t04-msg-unknown",
                        SessionMessage.role == "assistant",
                    )
                )
            )
            .scalars()
            .all()
        )
        assert rows[0].execution_id is None


@pytest.mark.asyncio
class TestEvidenceRowCarriesExecutionId:
    """证据行带执行号 ⇒ 数字可回溯到执行。"""

    async def test_evidence_row_carries_execution_id(
        self, dbSession: AsyncSession
    ) -> None:
        from app.services.evidence_record_service import persistSqlQueryEvidence

        executionId = uuid.uuid4()
        await persistSqlQueryEvidence(
            payload={
                "sql": "SELECT ID FROM ZJTH.PRECEIPT",
                "result_hash": "abc123",
                "row_count": 3,
            },
            sessionId="s-p103-t04-evidence",
            executionId=executionId,
        )

        rows = (
            (
                await dbSession.execute(
                    select(Evidence).where(
                        Evidence.session_id == "s-p103-t04-evidence"
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(rows) == 1
        assert rows[0].execution_id == executionId

    async def test_evidence_without_execution_is_null(
        self, dbSession: AsyncSession
    ) -> None:
        from app.services.evidence_record_service import persistSqlQueryEvidence

        await persistSqlQueryEvidence(
            payload={"sql": "SELECT 1", "result_hash": "h", "row_count": 1},
            sessionId="s-p103-t04-evidence-null",
        )

        rows = (
            (
                await dbSession.execute(
                    select(Evidence).where(
                        Evidence.session_id == "s-p103-t04-evidence-null"
                    )
                )
            )
            .scalars()
            .all()
        )
        assert rows[0].execution_id is None


@pytest.mark.asyncio
class TestQueryStateCarriesExecutionAndFingerprint:
    """会话状态带**最后一轮**的执行号与执行时指纹（续问路径判收窄用）。"""

    async def test_query_state_carries_execution_and_fingerprint(
        self, dbSession: AsyncSession
    ) -> None:
        executionId = uuid.uuid4()
        recordExecution(ExecutionSnapshot(executionId=executionId, datasourceId=1))
        recordPolicyDecision(
            PolicyDecisionSnapshot(
                datasourceId=1,
                fingerprint="3f9a1c2d4e5b6071",
                assets=frozenset({"v1:UNKNOWN:THBI:ZJTH:PRECEIPT"}),
            )
        )

        svc = ChatService()
        await svc._saveQueryState(
            dbSession,
            "s-p103-t04-state",
            question="各供应商的收货数量汇总",
            plan=None,
            sql="SELECT NAME, SUM(QTY) FROM PRECEIPT GROUP BY NAME",
            resultColumns=["NAME", "SUM_QTY"],
            userId=1,
            datasourceId=1,
        )

        rows = (
            (
                await dbSession.execute(
                    select(SessionQueryState).where(
                        SessionQueryState.session_id == "s-p103-t04-state"
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(rows) == 1
        assert rows[0].last_execution_id == executionId
        assert rows[0].policy_fingerprint == "3f9a1c2d4e5b6071"

    async def test_query_state_without_execution_is_null(
        self, dbSession: AsyncSession
    ) -> None:
        """无执行 ⇒ 两列 NULL = 未知（续问侧按「不可判」处理）。"""
        svc = ChatService()
        await svc._saveQueryState(
            dbSession,
            "s-p103-t04-state-null",
            question="你好",
            plan=None,
            sql=None,
            resultColumns=[],
            userId=1,
            datasourceId=1,
        )

        rows = (
            (
                await dbSession.execute(
                    select(SessionQueryState).where(
                        SessionQueryState.session_id == "s-p103-t04-state-null"
                    )
                )
            )
            .scalars()
            .all()
        )
        assert rows[0].last_execution_id is None
        assert rows[0].policy_fingerprint is None


class TestExecutionIdIsPerTurn:
    """★ 执行号必须**每轮一个**（回归：曾因跨轮复用同一号撞唯一键）。

    回归来历（P1-03.T04 开发期实测）：初版把「无号则生成」放在
    ``_runQueryWithRetry`` 里 ⇒ ContextVar 在同一任务内跨轮存活 ⇒ **第二轮
    复用了第一轮的执行号** ⇒ 同一 (session_id, execution_id) 出现两条
    assistant 行 ⇒ 撞 0210 的唯一键 ``uq_session_message_session_execution``
    ⇒ ``UniqueViolationError`` ⇒ 整个追问请求 500。

    ⇒ 现在的口径：**号在「本轮要跑查询的那一处」建立**（同步单步 / 流式单步），
    重试在同一轮内复用，下一轮另起一个号。
    """

    async def test_two_turns_in_one_session_get_distinct_execution_ids(
        self, dbSession: AsyncSession
    ) -> None:
        """同一会话两轮 ⇒ 两个不同的执行号 ⇒ 两条 assistant 行都能落。"""
        svc = ChatService()
        firstId = uuid.uuid4()
        recordExecution(ExecutionSnapshot(executionId=firstId, datasourceId=1))
        await svc._storeSessionMessages(
            dbSession,
            "s-p103-t04-two-turns",
            question="各供应商的收货数量汇总",
            answer="查询完成",
            sql="SELECT NAME, SUM(QTY) FROM PRECEIPT GROUP BY NAME",
        )

        secondId = uuid.uuid4()
        recordExecution(ExecutionSnapshot(executionId=secondId, datasourceId=1))
        await svc._storeSessionMessages(
            dbSession,
            "s-p103-t04-two-turns",
            question="本月销量如何",
            answer="查询完成",
            sql="SELECT NAME, SUM(QTY) FROM PRECEIPT GROUP BY NAME",
        )

        rows = (
            (
                await dbSession.execute(
                    select(SessionMessage)
                    .where(
                        SessionMessage.session_id == "s-p103-t04-two-turns",
                        SessionMessage.role == "assistant",
                    )
                    .order_by(SessionMessage.id.asc())
                )
            )
            .scalars()
            .all()
        )
        assert len(rows) == 2, "两轮 ⇒ 两条 assistant 行"
        ids = [r.execution_id for r in rows]
        assert ids == [firstId, secondId]
        assert len(set(ids)) == 2, "★ 每轮一个执行号（撞唯一键的根因）"
