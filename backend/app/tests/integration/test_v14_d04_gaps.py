"""V1.4 D04.02 · 实证计量/许可缺口回归（真实 PostgreSQL + 完整 API 链路）。

覆盖历史漏计链路与许可校验：

- 研究步骤 SQL 生成（``generateStepSql``）：两阶段 + 重试累加计量、失败/超时仍记账；
- 研究链路许可交集：受控数据源 + 空授权名单 ⇒ 拒绝外部模型（provider 调用 0 次）；
  授权名单内模型放行；显式选定模型同样过许可闸。
"""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.config import Settings
from app.domain.exceptions import ControlledDataModelDenied
from app.domain.models import DataSource, LlmConfig
from app.infrastructure.security.crypto import encryptApiKey
from app.models.system_config import SystemConfig
from app.services.model_gateway.authorization import peekAuthorization
from app.services.model_router_service import ModelRouterService
from app.services.research_agent_execution import (
    buildExecutionDeps,
    generateStepSql,
)
from app.services.research_agent_model_resolution import resolveModelConfig


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


class _FakeResponse:
    def __init__(self, promptTokens: int, completionTokens: int, modelName: str = "ext-model") -> None:
        self.content = "SELECT 1"
        self.promptTokens = promptTokens
        self.completionTokens = completionTokens
        self.modelName = modelName


class _FakeClient:
    """会记录调用次数的 LLM 替身（模拟计划 + SQL 两阶段调用）。"""

    def __init__(self, responses: list[object]) -> None:
        self._modelName = "ext-model"
        self._responses = list(responses)
        self.calls = 0

    async def complete(self, messages, **kwargs):
        self.calls += 1
        if not self._responses:
            raise AssertionError("unexpected extra complete() call")
        item = self._responses.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


class _FakeOntology:
    async def listClasses(self, session):
        return []


class _FakeNl2Sql:
    """按调用次数喂响应：首次计划 + SQL，若配置 raiseAfter 则之后抛错。"""

    def __init__(self, *, calls: int = 2, failAt: int | None = None) -> None:
        self._calls = calls
        self._failAt = failAt
        self.invocations = 0

    async def generateSql(self, question, classes, llmClient, config, **kwargs):
        self.invocations += 1
        for index in range(self._calls):
            if self._failAt is not None and index == self._failAt:
                raise TimeoutError("simulated timeout")
            await llmClient.complete([{"role": "user", "content": question}])
        return SimpleNamespace(sql="SELECT 1")


def _makeDeps(*, responses: list[object], calls: int = 2, failAt: int | None = None):
    recorded: list[dict] = []

    async def _recordUsage(session, **kwargs):
        recorded.append(kwargs)

    async def _resolveClient(session, *, state, emit, sessionId):
        return _FakeClient(responses), SimpleNamespace(model_name="ext-model", id=1)

    deps = buildExecutionDeps(
        runner=None,
        chart=None,
        ontology=_FakeOntology(),
        nl2sql=_FakeNl2Sql(calls=calls, failAt=failAt),
        resolveClient=_resolveClient,
        recordUsage=_recordUsage,
    )
    return deps, recorded


# ---------------------------------------------------------------------------
# research SQL metering
# ---------------------------------------------------------------------------


class TestResearchSqlMetering:
    async def test_two_stage_calls_accumulate_into_single_usage_row(self, dbSession) -> None:
        deps, recorded = _makeDeps(
            responses=[_FakeResponse(20, 10), _FakeResponse(30, 15)]
        )
        sql = await generateStepSql(
            dbSession,
            {"index": 0, "sub_question": "各供应商收货量"},
            sessionId="00000000-0000-0000-0000-000000000001",
            state={"question": "各供应商收货量", "esl": {}},
            emit=None,
            deps=deps,
            dialectArgs={},
        )
        assert sql == "SELECT 1"
        assert len(recorded) == 1
        row = recorded[0]
        assert row["purpose"] == "research_sql"
        assert row["promptTokens"] == 50
        assert row["completionTokens"] == 25
        assert row["modelName"] == "ext-model"

    async def test_partial_success_timeout_still_recorded_once(self, dbSession) -> None:
        """一次逻辑调用内部分成功（第 1 次拿到 token，第 2 次超时）⇒ 仍记账且只记一行。"""
        deps, recorded = _makeDeps(
            responses=[_FakeResponse(10, 5), TimeoutError("boom")], calls=2
        )
        sql = await generateStepSql(
            dbSession,
            {"index": 0},
            sessionId="00000000-0000-0000-0000-000000000002",
            state={"question": "q", "esl": {}},
            emit=None,
            deps=deps,
            dialectArgs={},
        )
        assert sql is None
        assert len(recorded) == 1
        row = recorded[0]
        assert row["purpose"] == "research_sql"
        assert row["promptTokens"] == 10
        assert row["completionTokens"] == 5


# ---------------------------------------------------------------------------
# research authorization
# ---------------------------------------------------------------------------


async def _seedDataSource(session, *, controlled: bool) -> DataSource:
    ds = DataSource(
        name="ZJTH",
        type="oracle",
        host="h",
        port=1521,
        database_name="svc",
        username="u",
        password_encrypted=encryptApiKey("secret"),
        is_active=True,
        is_default=True,
        table_acl_enabled=controlled,
    )
    session.add(ds)
    await session.commit()
    await session.refresh(ds)
    return ds


async def _seedModel(session, *, modelName: str = "ext-model") -> LlmConfig:
    config = LlmConfig(
        model_name=modelName,
        provider="openai_compatible_proxy",
        api_endpoint="https://api.deepseek.com/v1",
        api_key_encrypted=encryptApiKey("sk-test-secret"),
        cost_per_1k_input=Decimal("0.002"),
        cost_per_1k_output=Decimal("0.004"),
        cost_threshold=Decimal("100"),
        is_active=True,
        capability_type="chat",
    )
    session.add(config)
    await session.commit()
    await session.refresh(config)
    return config


async def _setAllowlist(session, value: str | None) -> None:
    existing = (
        await session.execute(
            select(SystemConfig).where(
                SystemConfig.key == "LLM_CONTROLLED_DATA_ALLOWED_MODELS"
            )
        )
    ).scalar_one_or_none()
    if value is None:
        if existing is not None:
            await session.delete(existing)
            await session.commit()
        return
    if existing is None:
        session.add(
            SystemConfig(
                key="LLM_CONTROLLED_DATA_ALLOWED_MODELS",
                value=value,
                description="受控数据授权名单",
            )
        )
    else:
        existing.value = value
    await session.commit()


class _Configs:
    def __init__(self, configs):
        self._configs = list(configs)

    async def list(self, session, activeOnly: bool = False):
        return list(self._configs)


def _emptyRouter() -> ModelRouterService:
    return ModelRouterService(settings=Settings(SESSION_BUDGET=0), affinityTurns=0)


class TestResearchAuthorizationGate:
    async def test_controlled_empty_allowlist_denies_external_model(self, dbSession) -> None:
        ds = await _seedDataSource(dbSession, controlled=True)
        config = await _seedModel(dbSession)
        await _setAllowlist(dbSession, None)
        created: list[object] = []

        def _factory(cfg):
            obj = SimpleNamespace(complete=_raisingComplete)
            created.append(obj)
            return obj

        with pytest.raises(ControlledDataModelDenied):
            await resolveModelConfig(
                _Configs([config]),
                _emptyRouter(),
                _factory,
                dbSession,
                question="q",
                sessionId="00000000-0000-0000-0000-000000000010",
                state={"datasourceId": ds.id, "question": "q"},
            )
        # 未授权 ⇒ 没有客户端被真正调用，上下文已复位
        assert all(not hasattr(o, "called") for o in created)
        assert peekAuthorization() is None

    async def test_allowlisted_external_model_is_allowed(self, dbSession) -> None:
        ds = await _seedDataSource(dbSession, controlled=True)
        config = await _seedModel(dbSession)
        await _setAllowlist(dbSession, "ext-model")
        selected = await resolveModelConfig(
            _Configs([config]),
            _emptyRouter(),
            lambda cfg: SimpleNamespace(),
            dbSession,
            question="q",
            sessionId="00000000-0000-0000-0000-000000000011",
            state={"datasourceId": ds.id, "question": "q"},
        )
        assert selected is not None
        assert selected.id == config.id
        assert peekAuthorization() is None

    async def test_explicit_preferred_model_is_also_gated(self, dbSession) -> None:
        ds = await _seedDataSource(dbSession, controlled=True)
        config = await _seedModel(dbSession)
        await _setAllowlist(dbSession, None)
        with pytest.raises(ControlledDataModelDenied):
            await resolveModelConfig(
                _Configs([config]),
                _emptyRouter(),
                lambda cfg: SimpleNamespace(),
                dbSession,
                question="q",
                sessionId="00000000-0000-0000-0000-000000000012",
                preferredModelId=config.id,
                state={"datasourceId": ds.id, "question": "q"},
            )
        assert peekAuthorization() is None


async def _raisingComplete(messages, **kwargs):
    raise AssertionError("unauthorized model must not be invoked")
