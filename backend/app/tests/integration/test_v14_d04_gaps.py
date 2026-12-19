"""V1.4 D04.02 · 实证计量/许可缺口回归（真实 PostgreSQL + 完整 API 链路）。

覆盖历史漏计链路与许可校验：

- 研究步骤 SQL 生成（``generateStepSql``）：两阶段 + 重试累加计量、失败/超时仍记账；
- 研究链路许可交集：受控数据源 + 空授权名单 ⇒ 拒绝外部模型（provider 调用 0 次）；
  授权名单内模型放行；显式选定模型同样过许可闸。
"""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from sqlalchemy import select

from app.config import Settings
from app.domain.exceptions import ControlledDataModelDenied
from app.domain.models import DataSource, LlmConfig, SessionTokenUsage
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


# ---------------------------------------------------------------------------
# feature rule / DQ rule / import enhancement metering (V1.4 D04.02 · V7)
# ---------------------------------------------------------------------------

ADMIN_HEADERS = {"X-User-Id": "test-admin", "X-User-Roles": "admin"}


class _Response:
    def __init__(self, content: str, pt: int, ct: int, model: str = "ext-model") -> None:
        self.content = content
        self.promptTokens = pt
        self.completionTokens = ct
        self.modelName = model


class _Client:
    def __init__(self, response: _Response) -> None:
        self._response = response
        self._modelName = response.modelName
        self.calls = 0

    async def complete(self, messages, **kwargs):
        self.calls += 1
        return self._response


async def _latestUsage(dbSession, sessionId: str) -> SessionTokenUsage:
    row = (
        await dbSession.execute(
            select(SessionTokenUsage)
            .where(SessionTokenUsage.session_id == sessionId)
            .order_by(SessionTokenUsage.id.desc())
            .limit(1)
        )
    ).scalars().first()
    assert row is not None, f"未找到计量行: sessionId={sessionId}"
    return row


class TestFeatureRuleParseMetering:
    async def test_parse_description_records_usage_once(self, client, dbSession) -> None:
        await _seedModel(dbSession)  # ext-model: 0.002/0.004 per 1k
        fake = _Client(
            _Response(
                '{"suggested_thresholds": [], "reasoning": "ok", "overall_confidence": 0.5, "warnings": []}',
                100,
                40,
            )
        )
        with patch("app.api.v1.feature_rules.createClient", return_value=fake):
            resp = await client.post(
                "/api/v1/feature-rules/parse-description",
                json={
                    "data_object": "SUPPLIER",
                    "data_layer": "FEATURE",
                    "target_level": "RISK",
                    "natural_language": "OTD 低于 90% 即高风险",
                },
                headers=ADMIN_HEADERS,
            )
        assert resp.status_code == 200, resp.text
        row = await _latestUsage(
            dbSession, "feature-rule-parse:SUPPLIER:FEATURE"
        )
        assert row.purpose == "feature_rule_parse"
        assert row.prompt_tokens == 100
        assert row.completion_tokens == 40
        assert row.model_name == "ext-model"
        assert row.cost_source == "measured"
        assert row.cost == Decimal("0.000360")

    async def test_parse_failure_still_meters(self, client, dbSession) -> None:
        await _seedModel(dbSession)
        fake = _Client(_Response("not-json", 10, 5))
        with patch("app.api.v1.feature_rules.createClient", return_value=fake):
            resp = await client.post(
                "/api/v1/feature-rules/parse-description",
                json={
                    "data_object": "SUPPLIER",
                    "data_layer": "FEATURE",
                    "target_level": "RISK",
                    "natural_language": "OTD 低于 90% 即高风险",
                },
                headers=ADMIN_HEADERS,
            )
        assert resp.status_code == 503, resp.text
        row = await _latestUsage(
            dbSession, "feature-rule-parse:SUPPLIER:FEATURE"
        )
        assert row.prompt_tokens == 10
        assert row.completion_tokens == 5

    async def test_unpriced_model_is_unknown_not_free(self, client, dbSession) -> None:
        fake = _Client(_Response(
            '{"suggested_thresholds": [], "reasoning": "ok", "overall_confidence": 0.5, "warnings": []}',
            10, 5, model="mystery-model",
        ))
        with patch("app.api.v1.feature_rules.createClient", return_value=fake):
            resp = await client.post(
                "/api/v1/feature-rules/parse-description",
                json={
                    "data_object": "SUPPLIER",
                    "data_layer": "FEATURE",
                    "target_level": "RISK",
                    "natural_language": "OTD 低于 90% 即高风险",
                },
                headers=ADMIN_HEADERS,
            )
        assert resp.status_code == 200, resp.text
        row = await _latestUsage(
            dbSession, "feature-rule-parse:SUPPLIER:FEATURE"
        )
        assert row.cost_source == "unknown"
        assert row.cost == Decimal("0")


class TestDqRuleParseMetering:
    async def test_parse_descriptions_records_usage(self, client, dbSession) -> None:
        from app.domain.models import OntologyProperty
        from app.tests.integration.test_dq_rule_generate_api import (
            ensureClassWithProperty,
        )

        await _seedModel(dbSession)
        classId = await ensureClassWithProperty(dbSession)
        prop = (
            await dbSession.execute(
                select(OntologyProperty).where(
                    OntologyProperty.class_id == classId
                )
            )
        ).scalars().one()
        prop.description = "状态字段，取值为 NEW、CONFIRMED"
        await dbSession.commit()

        content = (
            '{"suggestions": [{"property_name": "po_key", "kind": "allowed_values", '
            '"values": ["NEW", "CONFIRMED"], "confidence": 0.8, "rationale": "desc"}]}'
        )
        fake = _Client(_Response(content, 30, 10))
        with patch(
            "app.api.v1.data_quality_generate._getDefaultLlmClient",
            return_value=fake,
        ):
            resp = await client.post(
                "/api/v1/data-quality/rules/generate/parse-descriptions",
                json={"classId": classId},
                headers=ADMIN_HEADERS,
            )
        assert resp.status_code == 200, resp.text
        row = await _latestUsage(dbSession, f"dq-rule-parse:{classId}")
        assert row.purpose == "dq_rule_parse"
        assert row.prompt_tokens == 30
        assert row.completion_tokens == 10
        assert row.cost_source == "measured"
        assert row.cost == Decimal("0.000100")  # 30/1000*0.002 + 10/1000*0.004


class TestImportEnhanceMetering:
    async def test_import_preview_enhancer_usage_recorded_and_returned(
        self, client, dbSession
    ) -> None:
        from app.services.import_llm_enhancer import ImportLlmEnhancer
        from app.services.local_import_service import LocalImportService
        from app.tests.integration.test_local_import import (
            _FakeSchemaService,
            _create_datasource,
        )

        await _seedModel(dbSession)
        fake = _Client(_Response('{"tables": [], "filter_suggestions": {}}', 200, 50))
        service = LocalImportService(
            schema_service=_FakeSchemaService(),
            llm_enhancer=ImportLlmEnhancer(llm_client=fake),
        )
        client._transport.app.state.localImportService = service
        ds_id = await _create_datasource(client)

        resp = await client.post(
            f"/api/v1/datasources/{ds_id}/import-preview",
            json={"rules": {}},
            headers=ADMIN_HEADERS,
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["llmUsage"]["modelName"] == "ext-model"
        assert body["llmUsage"]["promptTokens"] == 200
        assert body["llmUsage"]["completionTokens"] == 50

        row = await _latestUsage(dbSession, f"import-enhance:{ds_id}")
        assert row.purpose == "import_schema_enhance"
        assert row.prompt_tokens == 200
        assert row.completion_tokens == 50
        assert row.cost_source == "measured"

    async def test_enhancer_keeps_usage_when_response_unparseable(self) -> None:
        from app.domain.schemas import ColumnSchemaRead, TableSchemaRead
        from app.services.import_llm_enhancer import ImportLlmEnhancer

        fake = _Client(_Response("not-json", 12, 3))
        enhancer = ImportLlmEnhancer(llm_client=fake)
        tables = [
            TableSchemaRead(
                table_name="t",
                columns=[ColumnSchemaRead(column_name="c", data_type="INT", nullable=True)],
            )
        ]
        result, usage = await enhancer.enhance_schema_with_usage(tables)
        assert result.tables[0].alias is None
        assert usage.promptTokens == 12
        assert usage.completionTokens == 3
        assert usage.totalTokens == 15


# ---------------------------------------------------------------------------
# embedding metering (V1.4 D04.02 · V7)
# ---------------------------------------------------------------------------


class _UsageEmbedClient:
    """带 token 用量的 embedding 客户端替身（类级方法让门面探测为真）。"""

    modelName = "bge-m3-mlx-8bit"

    def __init__(self, promptTokens: int = 42) -> None:
        self._promptTokens = promptTokens
        self.calls: list[list[str]] = []

    async def embedWithUsage(self, texts: list[str]):
        self.calls.append(list(texts))
        return [[0.1, 0.2] for _ in texts], self._promptTokens

    async def embed(self, texts: list[str]):
        vectors, _ = await self.embedWithUsage(texts)
        return vectors


async def _usageRows(dbSession, sessionId: str) -> list[SessionTokenUsage]:
    return list(
        (
            await dbSession.execute(
                select(SessionTokenUsage).where(
                    SessionTokenUsage.session_id == sessionId
                )
            )
        ).scalars().all()
    )


class TestEmbeddingMetering:
    async def test_generate_embedding_records_session_ledger_row(self, dbSession) -> None:
        from app.services.embedding_service import EmbeddingService

        client = _UsageEmbedClient(promptTokens=42)
        svc = EmbeddingService(client=client)
        vec = await svc.generateEmbedding("文档片段", purpose="document_vectorize")
        assert vec == [0.1, 0.2]

        rows = await _usageRows(dbSession, "embedding:document_vectorize")
        assert len(rows) == 1
        row = rows[0]
        assert row.purpose == "document_vectorize"
        assert row.prompt_tokens == 42
        assert row.completion_tokens == 0
        assert row.model_name == "bge-m3-mlx-8bit"
        assert row.cost == Decimal("0")
        # 无单价字段 ⇒ 成本未知（不是 measured / 免费）
        assert row.cost_source == "unknown"

    async def test_store_and_search_query_embedding_metered(self, dbSession, monkeypatch) -> None:
        from app.services import embedding_service as embedding_module
        from app.services.embedding_service import EmbeddingService

        monkeypatch.setattr(
            embedding_module.milvus, "insertQueryEmbedding", lambda **kwargs: None
        )
        monkeypatch.setattr(
            embedding_module.milvus, "searchQueryEmbedding", lambda *args, **kwargs: []
        )
        svc = EmbeddingService(client=_UsageEmbedClient(promptTokens=17))

        await svc.storeQueryEmbedding(
            sessionId="sess-embed-store", question="q", sql="SELECT 1"
        )
        storeRows = await _usageRows(dbSession, "sess-embed-store")
        assert len(storeRows) == 1
        assert storeRows[0].purpose == "query_embedding_store"
        assert storeRows[0].prompt_tokens == 17

        hits = await svc.searchSimilarQueries("q")
        assert hits == []
        searchRows = await _usageRows(dbSession, "embedding:query_embedding_search")
        assert len(searchRows) == 1
        assert searchRows[0].purpose == "query_embedding_search"
        assert searchRows[0].prompt_tokens == 17

    async def test_embed_without_purpose_does_not_double_count(self, dbSession) -> None:
        """wiki 等自行落独立账本的调用方不带 purpose ⇒ 门面不写会话账本。"""
        from app.services.embedding_service import EmbeddingService

        svc = EmbeddingService(client=_UsageEmbedClient(promptTokens=99))
        vectors, tokens, model = await svc.embedWithUsage(["wiki 文本"])
        assert vectors == [[0.1, 0.2]]
        assert tokens == 99
        assert model == "bge-m3-mlx-8bit"

        allRows = list(
            (await dbSession.execute(select(SessionTokenUsage))).scalars().all()
        )
        assert allRows == [], "不带 purpose 的 embedWithUsage 不得写会话账本（防双计）"


# ---------------------------------------------------------------------------
# Agent direct run metering / authorization (V1.4 D04.02 · V7)
# ---------------------------------------------------------------------------


class TestAgentDirectRunGaps:
    async def test_direct_run_records_session_ledger_usage(self, dbSession) -> None:
        from app.tests.unit.test_agent_runtime_service import (
            _agent,
            _fakeTool,
            _runtime,
        )

        service, _ = _runtime(
            entity=_agent("SUPPLIER_RISK_AGENT"),
            tools={"supplier_risk": _fakeTool("supplier_risk")},
        )
        run = await service.run(
            session=dbSession,
            agent_code="SUPPLIER_RISK_AGENT",
            input_text="评估供应商 100001",
            usageSessionId="agent-run:SUPPLIER_RISK_AGENT",
        )
        assert run.tokens_used == 7
        rows = await _usageRows(dbSession, "agent-run:SUPPLIER_RISK_AGENT")
        assert len(rows) == 1
        row = rows[0]
        assert row.purpose == "agent_runtime_direct"
        assert row.prompt_tokens == 7
        assert row.model_name == "fake-llm"
        assert row.cost_source == "unknown"

    async def test_direct_run_denies_unauthorized_external_model(
        self, dbSession
    ) -> None:
        from app.services.agent_runtime_service import AgentRuntimeService
        from app.services.agent_tool_config_registry import AgentToolConfigRegistry
        from app.services.agent_tools import AgentTool, ToolResult
        from app.tests.unit.test_agent_runtime_service import (
            _FakeAgentService,
            _FakeBindingCache,
            _agent,
        )
        from unittest.mock import AsyncMock

        ds = await _seedDataSource(dbSession, controlled=True)
        config = await _seedModel(dbSession)
        await _setAllowlist(dbSession, None)
        calls: list[int] = []

        async def _handler(session, args, ctx):
            calls.append(1)
            return ToolResult(data={}, answer="should not run", tokens_used=1)

        tool = AgentTool(
            name="supplier_risk",
            description="fake",
            data_object="SUPPLIER",
            data_layers=(),
            input_schema={},
            arg_extractor=lambda raw: {"key": "100001"},
            handler=_handler,
        )
        registry = AgentToolConfigRegistry()
        registry._loaded = True
        registry._tools = {"supplier_risk": tool}
        registry.reload_one = AsyncMock()
        service = AgentRuntimeService(
            registry=registry,
            agentService=_FakeAgentService(_agent("SUPPLIER_RISK_AGENT")),
            bindingCache=_FakeBindingCache(),
        )
        with pytest.raises(ControlledDataModelDenied):
            await service.run(
                session=dbSession,
                agent_code="SUPPLIER_RISK_AGENT",
                input_text="评估供应商 100001",
                llm_factory=lambda cfg: SimpleNamespace(),
                llm_config=config,
                datasource=ds,
                usageSessionId="agent-run:denied",
            )
        assert calls == [], "未授权外部模型不得执行（provider 调用 0 次）"
        assert await _usageRows(dbSession, "agent-run:denied") == []


# ---------------------------------------------------------------------------
# V1.4 D04.04 / V10 / V38: one round = four model calls vs affinity window
# ---------------------------------------------------------------------------


class TestAffinityWindowVsRoundCalls:
    async def test_one_round_four_provider_calls_but_turn_count_counts_rows(
        self, client, dbSession, monkeypatch
    ) -> None:
        """一轮 4 次模型调用（计划/SQL/图表标签/回答）⇒ 3 行计量 ⇒ 默认窗口 3 一轮即失效。"""
        from app.services.model_router_service import ModelRouterService
        from app.services.token_usage_service import TokenUsageService
        from app.services.usage_reconciliation_service import loadUsageRows
        from app.tests.integration.test_chat_api import (
            _PipelineLlm,
            _chat_payload,
        )
        from app.tests.integration.test_v13_d04_route_policy import (
            _installChatFakes,
            _seedDatasource,
            _seedModel,
            _seedOntologyClass,
        )

        await _seedModel(
            dbSession, modelName="ext-model", costInput=0.001
        )  # 10/5 tokens per call => 0.00002 USD/call
        ds = await _seedDatasource(dbSession, controlled=False)
        await _seedOntologyClass(dbSession)

        inner = _PipelineLlm()
        stages: list[str] = []

        class _Spy:
            async def complete(self, messages, **kwargs):
                system = messages[0].content if messages else ""
                if "解析为查询计划" in system:
                    stages.append("plan")
                elif "生成 SQL 时必须" in system:
                    stages.append("sql")
                elif "图表语义分类器" in system:
                    stages.append("chart_label")
                else:
                    stages.append("answer")
                return await inner.complete(messages, **kwargs)

        spy = _Spy()
        _installChatFakes(monkeypatch, llm=spy, affinityTurns=3)

        resp = await client.post(
            "/api/v1/chat",
            json=_chat_payload("各供应商的收货数量汇总", ds.id, "aff-v1"),
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["tokensUsed"] == 60
        assert len(stages) == 4, f"一轮应有 4 次模型调用，实际 {stages}"
        assert sorted(stages) == ["answer", "chart_label", "plan", "sql"]

        rows = await loadUsageRows(dbSession, sessionId="aff-v1")
        assert len(rows) == 3, (
            "账本行数 = 3（计划+SQL 合并为一行 nl2sql）；与 4 次 provider 调用分开计"
        )
        turnCount = await TokenUsageService().getSessionTurnCount(dbSession, "aff-v1")
        assert turnCount == 3
        affinityTurns = ModelRouterService()._settings.sessionAffinityTurns
        assert affinityTurns == 3
        # 窗口按「计量行数」计：一轮结束后 3 < 3 不成立 ⇒ 第二轮起亲和失效
        assert turnCount >= affinityTurns

        # 四次调用费用与账本合计一致（逐次记录；无漏记/双计）
        perCallCost = Decimal("0.00002")
        assert sum((r.cost for r in rows), Decimal("0")) == perCallCost * 4
        assert Decimal(str(body["cost"])) == perCallCost * 4

    def test_router_affinity_window_is_row_count_not_qa_round(self) -> None:
        """路由器只认 sessionTurnCount（= 计量行数）：turnCount=3 时已出窗。"""
        from app.services.model_router_service import (
            ModelRouterService,
            RoutingContext,
        )

        class _TC:
            def countTokens(self, model, prompt):
                return 1

        class _Rng:
            def random(self):
                return 0.5

        def _cfg(id_: int, name: str, weight: int):
            return SimpleNamespace(
                id=id_,
                model_name=name,
                provider="ollama",
                capability_type="chat",
                is_active=True,
                weight=weight,
                cost_per_1k_input=Decimal("0.001"),
                cost_per_1k_output=Decimal("0.002"),
                cost_threshold=Decimal("100"),
            )

        prior = _cfg(1, "prior", 0)
        other = _cfg(2, "other", 10)
        router = ModelRouterService(
            tokenCounter=_TC(),
            settings=Settings(SESSION_BUDGET=100),
            rng=_Rng(),
            affinityTurns=3,
        )
        # turnCount=2 < 3 ⇒ 亲和窗口内：即使 prior 权重 0 也沿用 prior
        assert (
            router.selectModel(
                [prior, other],
                "q",
                RoutingContext(sessionId="s", sessionTurnCount=2, priorModelId=1),
            ).id
            == 1
        )
        # turnCount=3（一轮 4 次调用后的行数）⇒ 不再 < 3 ⇒ 亲和失效，按加权选 other
        assert (
            router.selectModel(
                [prior, other],
                "q",
                RoutingContext(sessionId="s", sessionTurnCount=3, priorModelId=1),
            ).id
            == 2
        )


# ---------------------------------------------------------------------------
# D04-C05 / 并发硬额度：受限请求不调用外部模型
# ---------------------------------------------------------------------------


class TestConcurrencyHardLimit:
    async def test_over_limit_waiter_cancelled_never_calls_provider(self) -> None:
        """并发硬上限 1：超额的等待请求被取消 ⇒ provider 调用 0 次（不超发/不烧钱）。"""
        import asyncio

        from app.infrastructure.llm import concurrency as concurrencyModule
        from app.infrastructure.llm.concurrency import (
            LLMConcurrencyManager,
            acquire_llm_concurrency,
            reset_llm_concurrency_manager,
        )

        reset_llm_concurrency_manager()
        concurrencyModule._llm_concurrency_manager = LLMConcurrencyManager(limit=1)
        providerCalls: list[int] = []
        holderStarted = asyncio.Event()
        releaseHolder = asyncio.Event()

        async def _holder() -> None:
            async with acquire_llm_concurrency():
                holderStarted.set()
                await releaseHolder.wait()

        async def _limitedRequest() -> None:
            async with acquire_llm_concurrency():
                # 只有拿到槽位才会走到 provider 调用
                providerCalls.append(1)

        holder = asyncio.create_task(_holder())
        await holderStarted.wait()
        waiter = asyncio.create_task(_limitedRequest())
        await asyncio.sleep(0.05)
        waiter.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiter
        releaseHolder.set()
        await holder
        assert providerCalls == [], "超额受限请求不得调用外部模型"
        reset_llm_concurrency_manager()
