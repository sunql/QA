"""ChatService 编排单元测试（纯逻辑，无 IO）。

mock 全部依赖，验证：
- 闲聊快捷路径（不调 LLM、不记录 Token）
- 完整流水线（NL2SQL → 执行 → 图表 → 回答 → 记录 3 次 usage）
- 数据源不存在抛 NotFoundError
- NL2SQL 重试耗尽抛 Nl2SqlError
触 DB 的会话状态/上下文/查询状态测试已迁至
integration/test_chat_service_state.py（【迁移：真实 PG】第三批）。
"""

from __future__ import annotations

import asyncio
import html
import logging
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.dependencies import CurrentUser
from app.domain.enums import ChartType, DataSourceType, IntentType
from app.domain.exceptions import LlmClientError, Nl2SqlError, NotFoundError, ValidationError
from app.domain.models import (
    DataSource,
    LlmConfig,
    OntologyClass,
    OntologyJoin,
    OntologyMetric,
    OntologyProperty,
    SessionQueryState,
)
from app.domain.query_plan import PlanResult, QueryPlan
from app.domain.schemas import (
    ChatRequest,
    HistoryMessage,
    OntologyMetricCreate,
    OntologyPropertyUpdate,
)
from app.services.kpi_catalog_service import KpiCatalogService
from app.services.chat_service import (
    ChatService,
    _statePlan,
    _getClassLayer,
    _isDimensionHint,
    _isExplicitOdsRequest,
    _STATE_HISTORY_FIELD_LIMIT_DEFAULT,
    _LAYER_RANK,
)
from app.services.unanswerable_suggestion import _buildUnanswerableSuggestion
from app.services.nl2sql_service import SqlResult
from app.services.step_query_planner import MultiStepPlan, StepPlan, StepQueryPlanner
from app.services.value_sampler import clearValueSampleCache


@pytest.fixture(autouse=True)
def _isolate_value_sample_cache():
    """值域采样模块缓存按测试隔离，避免跨测试/跨文件命中导致断言失真（2-1）。"""
    clearValueSampleCache()
    yield
    clearValueSampleCache()


@pytest.fixture(autouse=True)
def _stub_ensure_draft_kpi(monkeypatch):
    """B5：_FakeSession 撑不起 ensureDraftForMetric 的真实查询（MagicMock 恒真值
    会把 mock 垃圾塞进答案尾注）。单测里把它 stub 成抛错 → 走 best-effort
    降级路径（无尾注，确定性）；真实建户头行为由
    integration/test_chat_metric_draft_kpi.py 全链路覆盖。"""
    async def _raise(self, session, metric, **kwargs):
        raise RuntimeError("unit: draft KPI creation stubbed off")

    monkeypatch.setattr(KpiCatalogService, "ensureDraftForMetric", _raise)


# 测试用查询结果（与 test_chat_service_stream.py 同构，供本文件的 affinity 测试使用）
_ROWS = [{"NAME": "A", "QTY": Decimal(10)}, {"NAME": "B", "QTY": Decimal(20)}]


class _Resp:
    def __init__(self, content: str) -> None:
        self.content = content
        self.modelName = "test-model"
        self.promptTokens = 10
        self.completionTokens = 5


class _PipelineLlm:
    """按 prompt 内容路由回复的假客户端：计划 JSON / SQL / 标签分类 / 回答。

    图表阶段现在**不产出 option**：决策引擎定 kind、渲染器画图，LLM 只在规则歧义
    时给一个语义标签。分类调用落到最后的 else（回一句自然语言）—— 它不是白名单
    标签，等价于「分类器答非所问」，用于走「保留规则原判」那条路径。
    """

    def __init__(self) -> None:
        self.calls: list[list[tuple[str, str]]] = []

    async def complete(self, messages: list, **kwargs) -> _Resp:
        self.calls.append([(m.role, m.content) for m in messages])
        system = messages[0].content
        if "解析为查询计划" in system:
            # ReAct 第一阶段：2026-09-27 方案B 后 _isEmptyPlan 把"仅 target"
            # 判为 PLAN_EMPTY 走重试，3 次后抛 Nl2SqlError ⇒ 测试红。
            # conditions 字段不参与 validatePlan 校验，也不进
            # _buildDataQualityBadges 的 selectedClasses 路径。
            content = (
                '{"target":"各供应商的收货数量汇总",'
                '"conditions":["1=1"]}'
            )
        elif "生成 SQL 时必须" in system:
            content = (
                "```sql\nSELECT NAME, SUM(QTY) AS TOTAL_QTY FROM ZJTH.PRECEIPT "
                "GROUP BY NAME FETCH FIRST 10 ROWS ONLY\n```"
            )
        else:
            content = "查询完成，共 2 条记录，各供应商收货量分布如下。"
        return _Resp(content)


class _FakeSession:
    """最小假会话：查询返回空；add_all/add/commit/refresh 为 no-op 并记录。

    可选注入 modelConfigs，让 select(LlmConfig) 返回指定列表（默认仍为 []），
    供「显式 modelId 选取模型」相关用例验证；不注入时与历史行为完全一致。
    只在语句目标是 LlmConfig 时返回注入项，其他查询维持历史空集行为，避免干扰
    会话消息 / 数据源 / 本体等查询路径。

    `info` 不是假会话的额外装饰：SQLAlchemy `Session.info` 是恒存在的公开字典，
    H4 断连兜底状态就挂在它上面（`attachStreamPersistState`）。省掉它等于让假会话说
    「真实会话没有这个属性」，流式用例会整体报 AttributeError 而非测出行为差异。
    """

    def __init__(self, modelConfigs: list[LlmConfig] | None = None) -> None:
        self.added: list[object] = []
        self._modelConfigs: list[LlmConfig] = list(modelConfigs or [])
        self.info: dict = {}

    async def execute(self, stmt):
        isLlmQuery = any(
            desc.get("entity") is LlmConfig
            for desc in getattr(stmt, "column_descriptions", [])
        )
        rows: list = list(self._modelConfigs) if isLlmQuery else []

        class _Scalars:
            def all(self) -> list:
                return list(rows)

            def first(self):
                return rows[0] if rows else None

        class _Result:
            def scalars(self):
                return _Scalars()

            def scalar_one_or_none(self):
                return None

            def all(self) -> list:
                return list(rows)

        return _Result()

    def add_all(self, entities: list[object]) -> None:
        self.added.extend(entities)

    def add(self, entity: object) -> None:
        self.added.append(entity)

    async def commit(self) -> None:
        pass

    async def flush(self) -> None:
        pass

    async def refresh(self, entity: object) -> None:
        pass

    def begin_nested(self):
        """嵌套事务（savepoint）。

        2026-12-11（P0-06 17 红普查）：流式落库路径改用 ``session.begin_nested()``
        做 savepoint 隔离 ⇒ 假会话必须支持，否则整个流式用例报 AttributeError
        而非测出行为差异。这里返回一个空上下文管理器（无实际回滚语义）。
        """
        import contextlib

        return contextlib.nullcontext()


class _FakeDatasourceService:
    def __init__(self, ds: DataSource) -> None:
        self._ds = ds

    async def get(self, session, datasourceId: int) -> DataSource:
        if datasourceId != self._ds.id:
            raise NotFoundError(f"数据源 {datasourceId} 不存在")
        return self._ds


class _FakeOntologyService:
    """假本体服务：除 listClasses 外，支持领域命令（METRIC/DEFINE/MAP）所需方法并记录调用。"""

    def __init__(
        self,
        classes: list[OntologyClass] | None = None,
        metrics: list[OntologyMetric] | None = None,
        searchHits: list | None = None,
        joins: list | None = None,
    ) -> None:
        self._classes = classes or []
        self._metrics = metrics or []
        self.searchHits = searchHits or []
        self.joins = joins or []
        self.createdMetrics: list[OntologyMetricCreate] = []
        self.createdClasses: list = []
        self.updatedProperties: list[tuple[int, OntologyPropertyUpdate]] = []
        # actor 审计归属记录（2026-10-30）：真实 OntologyService 的 actor 是必填
        # keyword-only，替身必须同样必填（否则替身比真实更宽松 → 漏传 actor 时
        # 单测全绿而生产 TypeError）。这里额外记录调用参数供行为断言。
        self.createdMetricActors: list[str] = []
        self.createdClassActors: list[str] = []
        self.updatedPropertyActors: list[str] = []
        # 记录 searchByKeyword 的每次调用（Gap A 作用域断言用）
        self.searchCalls: list[dict] = []

    async def listClasses(self, session) -> list[OntologyClass]:
        return self._classes

    async def searchByKeyword(
        self, query, *, topK=5, typeFilter=None, classOntologyIds=None
    ) -> list:
        # 1-1：默认为空召回（触发回退全量）；测试可注入 searchHits 验证裁剪
        # classOntologyIds：Gap A 的本体类 id 作用域（None=不限/[]=deny-all）。
        # 记录收到的作用域，供接线断言用。
        self.searchCalls.append({
            "query": query, "topK": topK, "typeFilter": typeFilter,
            "classOntologyIds": classOntologyIds,
        })
        return self.searchHits

    async def listMetrics(self, session) -> list[OntologyMetric]:
        return self._metrics

    async def listJoins(self, session) -> list:
        # join 目录（运行时 JOIN 唯一真源）；单测默认无 join 边
        return self.joins

    async def createMetric(
        self,
        session,
        dto: OntologyMetricCreate,
        *,
        actor: str,
        actor_departments: str | None = None,
    ) -> OntologyMetric:
        self.createdMetrics.append(dto)
        self.createdMetricActors.append(actor)
        return OntologyMetric(
            id=99, metric_name=dto.metric_name, formula=dto.formula, agg_function=dto.agg_function
        )

    async def createClass(
        self,
        session,
        dto,
        *,
        actor: str,
        actor_departments: str | None = None,
        sync_embedding: bool = True,
    ) -> OntologyClass:
        self.createdClasses.append(dto)
        self.createdClassActors.append(actor)
        return OntologyClass(
            id=98,
            class_name=dto.class_name,
            class_alias=dto.class_alias,
            description=dto.description,
        )

    async def updateProperty(
        self,
        session,
        id: int,
        dto: OntologyPropertyUpdate,
        *,
        actor: str,
        actor_departments: str | None = None,
    ) -> OntologyProperty:
        self.updatedProperties.append((id, dto))
        self.updatedPropertyActors.append(actor)
        return OntologyProperty(id=id, class_id=1, property_name="x", data_type="STRING")


class _FakeAdapter:
    def __init__(self, rows: list[dict]) -> None:
        self._rows = rows
        self.executedSql: str | None = None

    async def execute_read_only(self, sql: str) -> list[dict]:
        self.executedSql = sql
        return self._rows


class _FlakyAdapter(_FakeAdapter):
    """前 failTimes 次执行抛异常，之后成功；记录每次执行（1-3 重试测试用）。"""

    def __init__(self, rows: list[dict], failTimes: int = 1) -> None:
        super().__init__(rows)
        self._failTimes = failTimes
        self.executedSqls: list[str] = []

    async def execute_read_only(self, sql: str) -> list[dict]:
        self.executedSqls.append(sql)
        if self._failTimes > 0:
            self._failTimes -= 1
            raise RuntimeError("ORA-00942: 表或视图不存在")
        return self._rows


class _RecordingAdapter(_FakeAdapter):
    """记录全部 execute_read_only 调用（值域采样 DISTINCT + 真实查询，2-1 用）。"""

    def __init__(self, rows: list[dict]) -> None:
        super().__init__(rows)
        self.sqls: list[str] = []

    async def execute_read_only(self, sql: str) -> list[dict]:
        self.sqls.append(sql)
        return await super().execute_read_only(sql)


class _SamplingFailureAdapter(_FakeAdapter):
    """采样 SQL（含 DISTINCT）抛错、真实查询正常：验证值域采样整体降级（2-1）。"""

    async def execute_read_only(self, sql: str) -> list[dict]:
        if "DISTINCT" in sql:
            raise RuntimeError("业务库不可达")
        return await super().execute_read_only(sql)


class _FakeRouter:
    def __init__(self, config: LlmConfig, fallback: LlmConfig | None = None) -> None:
        self._config = config
        self._fallback = fallback
        self.calls: list[object] = []

    def selectModel(self, configs, prompt, ctx) -> LlmConfig:
        self.calls.append(ctx)
        return self._config

    def selectFallbackModel(self, configs, excludeId) -> LlmConfig | None:
        return self._fallback


class _UnanswerablePipelineLlm(_PipelineLlm):
    """ReAct 第一阶段返回 target=无法回答 的空计划（模型判定问题超出本体范围）。

    若 SQL 生成被调用，system 含"生成 SQL 时必须"，走 super().complete 追加一次调用，
    因此 len(calls)==1 即证明 SQL 生成被跳过。failForModel 使主模型在计划阶段即失败
    （验证降级后由 fallback 服务的模型名上报）。
    """

    def __init__(self, failForModel: str | None = None) -> None:
        super().__init__()
        self._failForModel = failForModel

    async def complete(self, messages, **kwargs) -> _Resp:
        if self._failForModel is not None and kwargs.get("model") == self._failForModel:
            raise LlmClientError(f"模型 {self._failForModel} 服务不可用")
        system = messages[0].content
        if "解析为查询计划" in system:
            self.calls.append([(m.role, m.content) for m in messages])
            return _Resp('{"target":"无法回答"}')
        return await super().complete(messages, **kwargs)


class _FlakyLlm(_PipelineLlm):
    """指定模型名调用时抛 LlmClientError（模拟主模型不可用），其余正常回复。"""

    def __init__(self, failForModel: str) -> None:
        super().__init__()
        self._failForModel = failForModel

    async def complete(self, messages, **kwargs):
        if kwargs.get("model") == self._failForModel:
            raise LlmClientError(f"模型 {self._failForModel} 服务不可用")
        return await super().complete(messages, **kwargs)


class _FakeEmbeddingService:
    """假 embedding 服务：记录 storeQueryEmbedding 调用，可注入 searchSimilarQueries 命中（1-2）。"""

    def __init__(self, similarQueries: list | None = None, raiseOnSearch: bool = False) -> None:
        self.stored: list[dict] = []
        self.similarQueries = similarQueries or []
        self.raiseOnSearch = raiseOnSearch
        self.searchCalls: list[tuple[str, dict]] = []

    async def storeQueryEmbedding(self, **kwargs) -> None:
        self.stored.append(kwargs)

    async def searchSimilarQueries(self, question: str, **kwargs) -> list:
        self.searchCalls.append((question, kwargs))
        if self.raiseOnSearch:
            raise RuntimeError("Milvus 不可用")
        return self.similarQueries


class _FakeTokenUsage:
    def __init__(self) -> None:
        self.records: list[dict] = []
        self.cost = Decimal("0.001")
        self.turnCount = 2
        self.lastModelId = 1

    async def getSessionCost(self, session, sessionId: str) -> Decimal:
        return self.cost

    async def getSessionTurnCount(self, session, sessionId: str) -> int:
        return self.turnCount

    async def getLastModelId(self, session, sessionId: str) -> int | None:
        return self.lastModelId

    async def recordUsage(self, session, **kwargs) -> None:
        self.records.append(kwargs)


def _config() -> LlmConfig:
    return LlmConfig(
        id=1,
        model_name="test-model",
        provider="openai",
        cost_per_1k_input=Decimal("0.001"),
        cost_per_1k_output=Decimal("0.002"),
    )


def _datasource() -> DataSource:
    return DataSource(
        id=1,
        name="ZJTH",
        type=DataSourceType.ORACLE,
        host="h",
        port=1521,
        database_name="svc",
        username="u",
        password_encrypted="cipher",
    )


def _dto(question: str, datasourceId: int = 1) -> ChatRequest:
    return ChatRequest(sessionId="s1", question=question, datasourceId=datasourceId)


# 领域写命令（/metric、/define、/map）在 ChatService 层需 admin —— 与生产链路
# 一致：`POST /chat` 必然带登录用户，这里必须显式给出，不能靠 None 默认放行。
_ADMIN_USER = CurrentUser(userId="unit-admin", roles=("admin",))


def _buildService(
    *,
    datasource: DataSource | None = None,
    classes: list[OntologyClass] | None = None,
    rows: list[dict] | None = None,
    router: _FakeRouter | None = None,
    llm: _PipelineLlm | None = None,
    ontology: _FakeOntologyService | None = None,
    adapter: _FakeAdapter | None = None,
    embedding: _FakeEmbeddingService | None = None,
) -> tuple[ChatService, _PipelineLlm, _FakeTokenUsage, _FakeAdapter]:
    llm = llm or _PipelineLlm()
    datasourceService = _FakeDatasourceService(datasource or _datasource())
    ontologyService = ontology or _FakeOntologyService(classes or [])
    adapter = adapter or _FakeAdapter(rows or [{"NAME": "A", "QTY": Decimal(10)}, {"NAME": "B", "QTY": Decimal(20)}])
    tokenUsage = _FakeTokenUsage()
    service = ChatService(
        datasourceService=datasourceService,
        ontologyService=ontologyService,
        modelRouterService=router or _FakeRouter(_config()),
        tokenUsageService=tokenUsage,
        embeddingService=embedding or _FakeEmbeddingService(),
        llmFactory=lambda config: llm,
        adapterProvider=lambda datasourceId, ds: adapter,
    )
    return service, llm, tokenUsage, adapter


class TestChatService:
    async def test_chitchat_short_circuits_without_llm(self) -> None:
        service, llm, tokenUsage, _ = _buildService()
        session = _FakeSession()
        response = await service.processMessage(_dto("你好"), session)
        assert response.intent == IntentType.CHITCHAT.value
        assert "智能问答助手" in response.answer
        assert response.sql is None
        assert response.tokensUsed == 0
        assert response.modelName is None  # 闲聊未调用任何模型
        assert llm.calls == []
        assert tokenUsage.records == []
        # 4-4：闲聊轮也持久化消息（user + assistant），历史链不断
        assert len(session.added) == 2

    async def test_full_pipeline_returns_complete_response(self) -> None:
        service, llm, tokenUsage, adapter = _buildService()
        response = await service.processMessage(_dto("各供应商的收货数量汇总"), _FakeSession())
        assert response.intent == IntentType.QUERY.value
        assert "PRECEIPT" in (response.sql or "")
        # 1 维 + 1 指标、无 formula → R12 分类比较（歧义 → 问一次标签分类器；
        # 假客户端答的不是白名单标签 → 保留规则原判 BAR）。旧值是 pie：
        # 那套「1 字符串 + 1 数值就画饼」的形状规则已被决策引擎取代。
        assert response.chartType == "bar"
        assert response.chartOption is not None
        assert response.data == [{"NAME": "A", "QTY": Decimal(10)}, {"NAME": "B", "QTY": Decimal(20)}]
        assert response.tokensUsed == 60  # 4 次调用 × 15（计划/校验 + SQL + 标签分类 + 回答）
        assert response.cost > 0
        assert response.modelName == "test-model"  # 实际服务的回答模型
        # ReAct 计划随响应返回（前端展示用）
        assert response.queryPlan is not None
        assert response.queryPlan["target"] == "各供应商的收货数量汇总"
        # 流水线顺序：计划 → SQL → 图表 → 回答
        assert len(llm.calls) == 4
        assert "解析为查询计划" in llm.calls[0][0][1]
        assert "生成 SQL 时必须" in llm.calls[1][0][1]
        assert adapter.executedSql is not None
        assert "GROUP BY NAME" in adapter.executedSql

    async def test_records_three_usages_with_purposes(self) -> None:
        service, _, tokenUsage, _ = _buildService()
        await service.processMessage(_dto("各供应商的收货数量汇总"), _FakeSession())
        assert [r["purpose"] for r in tokenUsage.records] == ["nl2sql", "chart", "answer"]
        assert all(r["modelConfigId"] == 1 for r in tokenUsage.records)
        assert all(r["modelName"] == "test-model" for r in tokenUsage.records)

    async def test_nl2sql_prompt_uses_datasource_dialect_and_username(self) -> None:
        """方言 + schema 前缀来自数据源（ORACLE / username=u）。"""
        service, llm, _, _ = _buildService()
        await service.processMessage(_dto("各供应商的收货数量汇总"), _FakeSession())
        # calls[1] 为第二阶段 SQL system prompt（calls[0] 为计划 prompt）
        system = llm.calls[1][0][1]
        assert "Oracle 数据库" in system
        assert "FETCH FIRST N ROWS ONLY" in system
        assert "u.表名" in system
        assert "FROM u.PRECEIPTD d JOIN u.PRECEIPT h" in system

    async def test_nl2sql_prompt_uses_mysql_dialect(self) -> None:
        mysqlDs = DataSource(
            id=1,
            name="mysql",
            type=DataSourceType.MYSQL,
            host="h",
            port=3306,
            database_name="db",
            username="root",
            password_encrypted="cipher",
        )
        service, llm, _, _ = _buildService(datasource=mysqlDs)
        await service.processMessage(_dto("各供应商的收货数量汇总"), _FakeSession())
        system = llm.calls[1][0][1]
        assert "MySQL 数据库" in system
        assert "LIMIT" in system
        assert "FETCH FIRST N ROWS ONLY" not in system
        # MySQL 无 schema 前缀惯例：不注入 prefix 提示，也不限定表名
        assert "表名使用 schema 前缀" not in system
        assert "root." not in system

    async def test_nl2sql_prompt_uses_postgresql_dialect(self) -> None:
        pgDs = DataSource(
            id=1,
            name="pg",
            type=DataSourceType.POSTGRESQL,
            host="h",
            port=5432,
            database_name="db",
            username="postgres",
            password_encrypted="cipher",
        )
        service, llm, _, _ = _buildService(datasource=pgDs)
        await service.processMessage(_dto("各供应商的收货数量汇总"), _FakeSession())
        system = llm.calls[1][0][1]
        assert "PostgreSQL 数据库" in system
        assert "LIMIT" in system
        assert "FETCH FIRST N ROWS ONLY" not in system
        assert "表名使用 schema 前缀" not in system

    async def test_datasource_not_found_raises(self) -> None:
        service, _, _, _ = _buildService()
        with pytest.raises(NotFoundError):
            await service.processMessage(_dto("各供应商的收货数量汇总", datasourceId=99), _FakeSession())

    # ---- 范围感知行数限制：scopeQuestion 透传（cases 22-23）----

    async def test_single_step_omits_scope_question(self) -> None:
        """23：单步场景下 scopeQuestion 应为 None（避免误把"上一轮历史"当成主问题范围）。"""
        service, _, _, _ = _buildService()

        captured: list[dict] = []

        class _CapturingNl2sql:
            async def generateValidatedPlan(self, question, classes, llmClient, modelConfig, **kwargs):
                captured.append({"stage": "plan", "question": question, **kwargs})
                return PlanResult(plan=QueryPlan(target="t"), promptTokens=6, completionTokens=4)

            async def generateSql(self, *args, **kwargs):
                class _R:
                    sql = "SELECT 1 FROM DUAL"
                    promptTokens = 3
                    completionTokens = 2
                    cachedTokens = None
                return _R()

        service._nl2sql = _CapturingNl2sql()
        await service.processMessage(_dto("列出所有收货记录"), _FakeSession())
        assert len(captured) == 1
        assert captured[0]["scopeQuestion"] is None

    async def test_multi_step_passes_original_question_as_scope(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """22：多步场景下 scopeQuestion 应透传主问题（主问题∪子问题做范围判定）。

        使用 monkeypatch.setattr（pytest 自动 teardown）保证 step_query_planner
        的 staticmethod 在测试结束后恢复原状——直接赋值 staticmethod(_fakeSplit)
        在 finally 还原时极易因静态/实例方法边界出错而污染其他测试。
        """
        service, _, _, _ = _buildService()

        # 多步路径会触发 _buildDriftWarning → schema introspection；本测试只关心 plan 透传，
        # 用 no-op stub 避免触达真实数据库。
        from app.domain.schemas import OntologyDriftReport

        class _NoDriftIntrospection:
            async def validateOntologyDrift(self, session, ds, classes):
                return OntologyDriftReport(
                    datasourceId=ds.id,
                    hasDrift=False,
                    schemaCached=False,
                    checkedTables=0,
                    missingTables=[],
                    missingColumns=[],
                )

        service._schemaIntrospection = _NoDriftIntrospection()

        captured: list[dict] = []

        class _CapturingNl2sql:
            async def generateValidatedPlan(self, question, classes, llmClient, modelConfig, **kwargs):
                captured.append({"stage": "plan", "question": question, **kwargs})
                # 多步每个子问题会调一次 generateValidatedPlan，scopeQuestion 都应是 dto.question
                return PlanResult(plan=QueryPlan(target="t"), promptTokens=6, completionTokens=4)

            async def generateSql(self, *args, **kwargs):
                class _R:
                    sql = "SELECT 1 FROM DUAL"
                    promptTokens = 3
                    completionTokens = 2
                    cachedTokens = None
                return _R()

        service._nl2sql = _CapturingNl2sql()

        def _fakeSplit(question: str):
            return MultiStepPlan(
                steps=(
                    StepPlan(index=0, description="第一步", sub_question="查各供应商采购额"),
                    StepPlan(index=1, description="汇总", sub_question="汇总", aggregation_only=True),
                ),
                aggregation_hint="汇总",
                original_question=question,
            )

        # 续跑分支：_FakeSession 不会真正落库；stub persistence 让 multi-step 跑通
        # 后续执行（markStepRunning 需要 stepsByIdx[index] 存在）。本测试只关心
        # 计划阶段的 scopeQuestion 透传，数据步骤实际执行不是测试范围。
        from app.services import multi_step_persistence as _msp

        class _FakeStepRun:
            def __init__(self, idx: int) -> None:
                self.step_index = idx
                self.status = "pending"
                self.sql = None
                self.data = None
                self.summary = None
                self.error = None
                self.skipped = False

        async def _fakeLoadSteps(session, runId):
            return [_FakeStepRun(i) for i in range(2)]

        async def _noop(*args, **kwargs):
            return None

        monkeypatch.setattr(StepQueryPlanner, "rule_based_split", staticmethod(_fakeSplit))
        monkeypatch.setattr(_msp, "loadSteps", _fakeLoadSteps)
        monkeypatch.setattr(_msp, "markStepRunning", _noop)
        monkeypatch.setattr(_msp, "finishStep", _noop)
        monkeypatch.setattr(_msp, "recordStepError", _noop)
        monkeypatch.setattr(_msp, "updateRun", _noop)
        monkeypatch.setattr(_msp, "loadRun", _fakeLoadSteps)
        monkeypatch.setattr(_msp, "adoptRunForResume", _noop)
        monkeypatch.setattr(_msp, "resetStepsFrom", _noop)
        await service.processMessage(_dto("2025年的采购情况：第一步查各供应商采购额"), _FakeSession())

        assert captured, "expected at least one plan call"
        # 子问题的 question 是 _fakeSplit 的产物，主问题（含年份）应作为 scopeQuestion 传入
        assert all(c["scopeQuestion"] == "2025年的采购情况：第一步查各供应商采购额" for c in captured)

    async def test_nl2sql_exhaustion_raises(self) -> None:
        service, _, _, _ = _buildService()

        class _BrokenNl2sql:
            async def generateValidatedPlan(self, question, classes, llmClient, modelConfig, **kwargs):
                raise Nl2SqlError("无法生成有效的查询计划")

            async def generateSql(self, question, classes, llmClient, modelConfig, **kwargs):
                raise Nl2SqlError("无法生成有效的查询 SQL")

        service._nl2sql = _BrokenNl2sql()
        with pytest.raises(Nl2SqlError):
            await service.processMessage(_dto("各供应商的收货数量汇总"), _FakeSession())

    async def test_routing_context_includes_session_metrics(self) -> None:
        service, _, _, _ = _buildService()
        router = service._modelRouter
        await service.processMessage(_dto("各供应商的收货数量汇总"), _FakeSession())
        assert len(router.calls) == 1
        ctx = router.calls[0]
        assert ctx.sessionId == "s1"
        assert ctx.sessionCost == 0.001
        assert ctx.sessionTurnCount == 2
        assert ctx.priorModelId == 1

    async def test_stores_query_embedding_after_nl2sql(self) -> None:
        service, _, _, _ = _buildService()
        await service.processMessage(_dto("各供应商的收货数量汇总"), _FakeSession())
        await asyncio.sleep(0)  # 向量存储为 fire-and-forget：让后台任务有机会完成
        assert len(service._embedding.stored) == 1
        record = service._embedding.stored[0]
        assert record["sessionId"] == "s1"
        assert record["question"] == "各供应商的收货数量汇总"
        assert record["sql"] is not None
        assert record["datasourceId"] == 1

    async def test_chitchat_does_not_store_embedding(self) -> None:
        service, _, _, _ = _buildService()
        await service.processMessage(_dto("你好"), _FakeSession())
        assert service._embedding.stored == []

    async def test_clarify_answers_without_sql(self) -> None:
        """CLARIFY：直接 LLM 解释概念，不执行 SQL、不生成图表、不更新查询状态。"""
        service, llm, tokenUsage, adapter = _buildService()
        response = await service.processMessage(_dto("什么是收货数量"), _FakeSession())
        assert response.intent == IntentType.CLARIFY.value
        assert response.sql is None
        assert response.data is None
        assert response.queryPlan is None
        assert response.chartOption is None
        # 仅一次 LLM 调用（clarify），未走查询流水线
        assert len(llm.calls) == 1
        assert "图表类型" not in llm.calls[0][1][1]
        assert adapter.executedSql is None
        assert [r["purpose"] for r in tokenUsage.records] == ["clarify"]
        assert service._embedding.stored == []

    # =========================================================================
    # 值域采样接线（2-1）
    # =========================================================================

    @staticmethod
    def _sampledClass() -> OntologyClass:
        # 表名不含 schema 限定：Oracle 采样 SQL 应烘焙 u. 前缀（ds.username）
        return OntologyClass(
            class_name="PRECEIPT",
            class_alias="收货单",
            source_table="PRECEIPT",
            properties=[
                OntologyProperty(
                    property_name="STATUS", data_type="STRING", source_column="STATUS_0"
                )
            ],
        )

    async def test_value_samples_flow_into_plan_and_sql_prompts(self) -> None:
        """2-1：查询意图对候选列做 DISTINCT 采样，值域注入计划与 SQL 两阶段 schema。"""
        adapter = _RecordingAdapter([{"NAME": "A"}, {"NAME": "B"}])
        service, llm, _, _ = _buildService(classes=[self._sampledClass()], adapter=adapter)
        response = await service.processMessage(_dto("各供应商的收货数量汇总"), _FakeSession())
        samplingCalls = [s for s in adapter.sqls if "DISTINCT" in s]
        assert samplingCalls, "查询意图应触发值域采样（访问业务库取 DISTINCT 值）"
        assert "DISTINCT STATUS_0" in samplingCalls[0]
        assert "FROM u.PRECEIPT" in samplingCalls[0]  # Oracle 前缀烘焙进采样 SQL
        assert response.sql is not None
        # 计划（calls[0]）与 SQL（calls[1]）两阶段 schema 都注入值域示例
        expected = "STATUS: STRING (column=STATUS_0) 值域示例: ['A', 'B']"
        assert expected in llm.calls[0][0][1]
        assert expected in llm.calls[1][0][1]

    async def test_sampling_failure_degrades_to_no_samples(self) -> None:
        """2-1：采样整体失败不影响流水线，schema 不带值域示例（增强非硬依赖）。"""
        service, llm, _, _ = _buildService(
            classes=[self._sampledClass()], adapter=_SamplingFailureAdapter(_ROWS)
        )
        response = await service.processMessage(_dto("各供应商的收货数量汇总"), _FakeSession())
        assert response.sql is not None
        assert response.data == _ROWS
        assert "值域示例" not in llm.calls[0][0][1]
        assert "值域示例" not in llm.calls[1][0][1]

    async def test_clarify_skips_value_sampling(self) -> None:
        """2-1：CLARIFY 不生成 WHERE，跳过采样，不访问业务库。"""
        adapter = _RecordingAdapter(_ROWS)
        service, llm, _, _ = _buildService(classes=[self._sampledClass()], adapter=adapter)
        response = await service.processMessage(_dto("什么是收货数量"), _FakeSession())
        assert response.intent == IntentType.CLARIFY.value
        assert adapter.sqls == []  # 未采样也未执行查询
        assert "值域示例" not in llm.calls[0][0][1]

    async def test_invalid_datasource_username_skips_prefix_baking(self) -> None:
        """2-1：非法 schema 前缀（连字符用户名）经白名单拒绝，采样与 schema 展示都不烘焙。"""
        weirdDs = DataSource(
            id=1,
            name="weird",
            type=DataSourceType.ORACLE,
            host="h",
            port=1521,
            database_name="svc",
            username="my-user",  # 含连字符，非合法标识符
            password_encrypted="cipher",
        )
        adapter = _RecordingAdapter([{"NAME": "A"}])
        service, llm, _, _ = _buildService(datasource=weirdDs, classes=[self._sampledClass()], adapter=adapter)
        await service.processMessage(_dto("各供应商的收货数量汇总"), _FakeSession())
        samplingCalls = [s for s in adapter.sqls if "DISTINCT" in s]
        assert samplingCalls
        assert "my-user." not in samplingCalls[0]
        assert "FROM PRECEIPT" in samplingCalls[0]  # 未烘焙，与 schema 文本一致
        assert "my-user.PRECEIPT" not in llm.calls[0][0][1]

    # =========================================================================
    # 图表类型覆盖 + 抽取实体回传（Phase 2）
    # =========================================================================

    async def test_chart_type_override_from_request(self) -> None:
        service, _, _, _ = _buildService()
        dto = _dto("各供应商的收货数量汇总")
        dto.chartType = ChartType.LINE
        response = await service.processMessage(dto, _FakeSession())
        assert response.chartType == ChartType.LINE.value

    async def test_chart_type_from_intent_keyword(self) -> None:
        """3-3/C3："换成柱状图"的意图抽取 chartType 贯通 _chartStep，不再自动推荐。"""
        service, _, _, _ = _buildService()
        response = await service.processMessage(_dto("换成柱状图"), _FakeSession())
        assert response.chartType == ChartType.BAR.value

    async def test_request_chart_type_wins_over_intent_keyword(self) -> None:
        """3-3：客户端显式 dto.chartType 优先于意图抽取（消息词 vs UI 选择）。"""
        service, _, _, _ = _buildService()
        dto = _dto("换成柱状图")
        dto.chartType = ChartType.LINE
        response = await service.processMessage(dto, _FakeSession())
        assert response.chartType == ChartType.LINE.value

    async def test_response_includes_extracted_entities(self) -> None:
        service, _, _, _ = _buildService()
        response = await service.processMessage(_dto("按地区汇总各供应商的销售额总额"), _FakeSession())
        assert response.extractedEntities is not None
        assert response.extractedEntities.dimension == "地区"
        assert response.extractedEntities.metric == "销售额"

    async def test_query_without_entities_has_none(self) -> None:
        service, _, _, _ = _buildService()
        response = await service.processMessage(_dto("各供应商的收货明细"), _FakeSession())
        assert response.extractedEntities is None

    # =========================================================================
    # 模型降级重试（5.4）
    # =========================================================================

    async def test_falls_back_to_cheapest_model_on_llm_error(self) -> None:
        primary = _config()
        fallback = LlmConfig(
            id=2,
            model_name="cheap-model",
            provider="openai",
            cost_per_1k_input=Decimal("0.0001"),
            cost_per_1k_output=Decimal("0.0002"),
        )
        service, llm, tokenUsage, _ = _buildService(
            router=_FakeRouter(primary, fallback=fallback),
            llm=_FlakyLlm(failForModel=primary.model_name),
        )
        response = await service.processMessage(_dto("各供应商的收货数量汇总"), _FakeSession())

        assert response.modelName == "cheap-model"  # 回答经降级后由 fallback 模型实际服务
        purposes = [r["purpose"] for r in tokenUsage.records]
        assert "fallback_nl2sql" in purposes
        assert "fallback_answer" in purposes
        assert "fallback_chart" not in purposes  # 图表内部回退规则，不触发模型降级
        assert "chart" not in purposes  # 图表失败回退规则，零 token 不记录
        # 降级后成功调用按实际服务模型计量
        nl2sqlRow = next(r for r in tokenUsage.records if r["purpose"] == "nl2sql")
        assert nl2sqlRow["modelConfigId"] == 2
        assert nl2sqlRow["modelName"] == "cheap-model"
        answerRow = next(r for r in tokenUsage.records if r["purpose"] == "answer")
        assert answerRow["modelConfigId"] == 2
        # 失败的原始调用记录 zero-token usage 用于审计
        fallbackRow = next(r for r in tokenUsage.records if r["purpose"] == "fallback_nl2sql")
        assert fallbackRow["modelConfigId"] == 1
        assert fallbackRow["promptTokens"] == 0
        assert fallbackRow["completionTokens"] == 0

    async def test_reraises_when_no_fallback_available(self) -> None:
        primary = _config()
        service, _, _, _ = _buildService(
            router=_FakeRouter(primary, fallback=None),
            llm=_FlakyLlm(failForModel=primary.model_name),
        )
        with pytest.raises(LlmClientError):
            await service.processMessage(_dto("各供应商的收货数量汇总"), _FakeSession())

    async def test_no_fallback_usage_on_success(self) -> None:
        service, _, tokenUsage, _ = _buildService()
        await service.processMessage(_dto("各供应商的收货数量汇总"), _FakeSession())
        assert all(not r["purpose"].startswith("fallback_") for r in tokenUsage.records)

    async def test_falls_back_on_nl2sql_error_with_consumed_tokens(self) -> None:
        """主模型两阶段（计划阶段）抛 Nl2SqlError 时，也应触发降级并计量已消耗 token。"""
        primary = _config()
        fallback = LlmConfig(
            id=2,
            model_name="cheap-model",
            provider="openai",
            cost_per_1k_input=Decimal("0.0001"),
            cost_per_1k_output=Decimal("0.0002"),
        )
        service, _, tokenUsage, _ = _buildService(
            router=_FakeRouter(primary, fallback=fallback),
        )

        class _RetryExhaustedNl2sql:
            async def generateValidatedPlan(self, question, classes, llmClient, modelConfig, **kwargs):
                # 主模型（test-model）计划校验耗尽；备选模型（cheap-model）能成功
                if modelConfig.model_name == "test-model":
                    raise Nl2SqlError(
                        "无法生成有效的查询计划",
                        detail="类 GHOST 不在本体",
                        tokens=(20, 10),
                    )
                return PlanResult(plan=QueryPlan(target="t"), promptTokens=6, completionTokens=4)

            async def generateSql(self, question, classes, llmClient, modelConfig, **kwargs):
                if modelConfig.model_name == "test-model":
                    raise Nl2SqlError("无法生成有效的查询 SQL", tokens=(30, 10))
                return SqlResult(sql="SELECT 1 FROM DUAL", promptTokens=5, completionTokens=3)

        service._nl2sql = _RetryExhaustedNl2sql()
        response = await service.processMessage(_dto("各供应商的收货数量汇总"), _FakeSession())

        # 降级审计行记录主模型已消耗的 token（来自 Nl2SqlError.tokens），而非 0/0
        fallbackRow = next(r for r in tokenUsage.records if r["purpose"] == "fallback_nl2sql")
        assert fallbackRow["modelConfigId"] == 1
        assert fallbackRow["promptTokens"] == 20
        assert fallbackRow["completionTokens"] == 10
        # 降级后成功调用按备选模型计量：plan(6,4) + sql(5,3) 聚合为单条 nl2sql 行
        nl2sqlRow = next(r for r in tokenUsage.records if r["purpose"] == "nl2sql")
        assert nl2sqlRow["modelConfigId"] == 2
        assert nl2sqlRow["modelName"] == "cheap-model"
        assert nl2sqlRow["promptTokens"] == 11
        assert nl2sqlRow["completionTokens"] == 7
        # tokensUsed 包含主模型浪费的 token：nl2sql 成功 18 + 浪费 30 + chart 15 + answer 15
        assert response.tokensUsed == 78
        # 本轮仅 NL2SQL 降级；回答仍由主模型服务，modelName 反映实际服务模型
        assert response.modelName == "test-model"

    async def test_filters_classes_by_relevant_keyword(self) -> None:
        """1-1：向量检索只召回相关类时，NL2SQL prompt 只渲染被召回的表。"""
        supplier = OntologyClass(
            id=1, class_name="Supplier", class_alias=None, description=None,
            source_table="SUPPLIER", properties=[],
        )
        receipt = OntologyClass(
            id=2, class_name="PRECEIPT", class_alias=None, description=None,
            source_table="PRECEIPT", properties=[],
        )
        ontology = _FakeOntologyService(
            classes=[supplier, receipt],
            searchHits=[SimpleNamespace(id=2)],  # 只召回 receipt
        )
        service, llm, _, _ = _buildService(ontology=ontology)
        await service.processMessage(_dto("收货数量"), _FakeSession())
        systemContent = llm.calls[1][0][1]  # 第二阶段 SQL prompt 的 system
        assert "PRECEIPT" in systemContent
        assert "SUPPLIER" not in systemContent  # 无关表被裁剪

    async def test_falls_back_to_all_classes_when_search_unavailable(self) -> None:
        """1-1：向量检索不可用时回退全量类，仍能回答而非报错。"""
        supplier = OntologyClass(
            id=1, class_name="Supplier", class_alias=None, description=None,
            source_table="SUPPLIER", properties=[],
        )
        receipt = OntologyClass(
            id=2, class_name="PRECEIPT", class_alias=None, description=None,
            source_table="PRECEIPT", properties=[],
        )

        class _BoomSearchOntology(_FakeOntologyService):
            async def searchByKeyword(
                self, query, *, topK=5, typeFilter=None, classOntologyIds=None
            ) -> list:
                raise RuntimeError("Milvus 不可用")

        service, llm, _, _ = _buildService(ontology=_BoomSearchOntology([supplier, receipt]))
        await service.processMessage(_dto("收货数量"), _FakeSession())
        systemContent = llm.calls[1][0][1]
        assert "SUPPLIER" in systemContent  # 回退全量 → Supplier 未被裁剪
        assert "PRECEIPT" in systemContent

    @staticmethod
    def _classes(*ids: int) -> list[OntologyClass]:
        return [
            OntologyClass(id=i, class_name=f"C{i}", class_alias=None, description=None,
                          source_table=f"T{i}", properties=[])
            for i in ids
        ]

    async def test_class_filter_logs_search_error_fallback(self, caplog) -> None:
        """1-1：检索抛错时回退全量并记 reason=search_error（供回退率聚合）。"""
        class _BoomSearchOntology(_FakeOntologyService):
            async def searchByKeyword(
                self, query, *, topK=5, typeFilter=None, classOntologyIds=None
            ) -> list:
                raise RuntimeError("Milvus 不可用")

        service, _, _, _ = _buildService(ontology=_BoomSearchOntology(self._classes(1)))
        with caplog.at_level(logging.INFO, logger="app.services.chat_service"):
            result, recall = await service._selectRelevantClasses(_FakeSession(), "收货数量", self._classes(1))
        assert [c.id for c in result] == [1]  # 回退全量
        assert "reason=search_error total=1" in caplog.text

    async def test_class_filter_logs_no_hits_fallback(self, caplog) -> None:
        """1-1：检索无命中时回退全量并记 reason=no_hits。"""
        classes = self._classes(1, 2)
        service, _, _, _ = _buildService(ontology=_FakeOntologyService(classes))
        with caplog.at_level(logging.INFO, logger="app.services.chat_service"):
            result, recall = await service._selectRelevantClasses(_FakeSession(), "收货数量", classes)
        assert result == classes
        assert "reason=no_hits total=2" in caplog.text

    async def test_class_filter_logs_no_match_fallback(self, caplog) -> None:
        """1-1：命中但无类 id 命中时回退全量并记 reason=no_match（带命中数）。"""
        classes = self._classes(1, 2)
        ontology = _FakeOntologyService(classes, searchHits=[SimpleNamespace(id=999)])
        service, _, _, _ = _buildService(ontology=ontology)
        with caplog.at_level(logging.INFO, logger="app.services.chat_service"):
            result, recall = await service._selectRelevantClasses(_FakeSession(), "收货数量", classes)
        assert result == classes
        assert "reason=no_match hits=1 total=2" in caplog.text

    async def test_class_filter_logs_successful_pruning(self, caplog) -> None:
        """1-1：命中全部可解析为真实类时 info 记录裁剪结果，不误告警。"""
        classes = self._classes(1, 2)
        ontology = _FakeOntologyService(classes, searchHits=[SimpleNamespace(id=2)])
        service, _, _, _ = _buildService(ontology=ontology)
        # 该日志点已随召回逻辑迁到 chat_recall（2026-11 拆分），故不限定 logger
        with caplog.at_level(logging.INFO):
            result, recall = await service._selectRelevantClasses(_FakeSession(), "收货数量", classes)
        assert [c.id for c in result] == [2]
        assert "本体类裁剪完成 pruned=1 total=2 hits=1" in caplog.text

    async def test_class_filter_warns_on_low_hit_match(self, caplog) -> None:
        """1-1：命中大多解析不到真实类（检索漂移）时告警，防裁剪悄悄失效。

        用 topK 远小于 schema 规模时的命中比例而非覆盖比例，避免大 schema 误报。
        """
        classes = self._classes(1, 2)
        ontology = _FakeOntologyService(
            classes, searchHits=[SimpleNamespace(id=1)] + [SimpleNamespace(id=i) for i in (50, 51, 52)]
        )
        service, _, _, _ = _buildService(ontology=ontology)
        with caplog.at_level(logging.INFO, logger="app.services.chat_service"):
            result, recall = await service._selectRelevantClasses(_FakeSession(), "收货数量", classes)
        assert [c.id for c in result] == [1]
        assert "本体类裁剪命中率过低 hits=4 matched=1 ratio=0.25" in caplog.text

    async def test_injects_few_shot_from_similar_queries(self) -> None:
        """1-2：语义相似的历史成功 SQL 注入 NL2SQL 的 system prompt（计划 + SQL 两阶段）。"""
        embedding = _FakeEmbeddingService(similarQueries=[
            SimpleNamespace(question="各供应商上月收货数量",
                            sql="SELECT NAME, SUM(QTY) FROM ZJTH.PRECEIPT GROUP BY NAME",
                            similarity=0.9),
            SimpleNamespace(question="本月销量",
                            sql="SELECT SUM(AMT) FROM ZJTH.PRECEIPT", similarity=0.7),
            SimpleNamespace(question="随便聊聊", sql=None, similarity=0.5),  # 无 SQL → 丢弃
        ])
        service, llm, _, _ = _buildService(embedding=embedding)
        await service.processMessage(_dto("各供应商的收货数量汇总"), _FakeSession())
        sqlSystem = next(c[0][1] for c in llm.calls if any("生成 SQL 时必须" in content for _, content in c))
        assert "SELECT NAME, SUM(QTY) FROM ZJTH.PRECEIPT" in sqlSystem
        assert "SELECT SUM(AMT) FROM ZJTH.PRECEIPT" in sqlSystem
        assert "随便聊聊" not in sqlSystem  # sql=None 的命中被过滤
        # 计划阶段同样注入
        planSystem = next(c[0][1] for c in llm.calls if any("解析为查询计划" in content for _, content in c))
        assert "SELECT NAME, SUM(QTY) FROM ZJTH.PRECEIPT" in planSystem
        # 检索按问题调用的 topK 与 datasourceId 传递正确
        assert embedding.searchCalls[0][1]["topK"] == 3
        assert embedding.searchCalls[0][1]["datasourceId"] == 1

    async def test_skips_few_shot_when_search_unavailable(self) -> None:
        """1-2：检索不可用/无相似命中时跳过注入，流水线不受影响。"""
        embedding = _FakeEmbeddingService(raiseOnSearch=True)
        service, llm, _, _ = _buildService(embedding=embedding)
        response = await service.processMessage(_dto("各供应商的收货数量汇总"), _FakeSession())
        assert response.sql is not None
        for call in llm.calls:
            for _, content in call:
                assert "历史查询示例" not in content

    async def test_skips_few_shot_when_hits_below_similarity(self) -> None:
        """1-2：相似度过低的命中视为噪音，不注入。"""
        embedding = _FakeEmbeddingService(similarQueries=[
            SimpleNamespace(question="无关问题", sql="SELECT 1 FROM DUAL", similarity=0.3),
        ])
        service, llm, _, _ = _buildService(embedding=embedding)
        await service.processMessage(_dto("各供应商的收货数量汇总"), _FakeSession())
        for call in llm.calls:
            for _, content in call:
                assert "历史查询示例" not in content

    async def test_execution_retry_keeps_few_shot(self) -> None:
        """1-2：执行报错回灌重试的 SQL 生成同样携带 few-shot 示例。"""
        adapter = _FlakyAdapter([{"NAME": "A", "QTY": Decimal(10)}], failTimes=1)
        embedding = _FakeEmbeddingService(similarQueries=[
            SimpleNamespace(question="上月收货数量",
                            sql="SELECT SUM(QTY) FROM ZJTH.PRECEIPT", similarity=0.9),
        ])
        service, llm, _, _ = _buildService(adapter=adapter, embedding=embedding)
        await service.processMessage(_dto("各供应商的收货数量汇总"), _FakeSession())
        sqlSystems = [
            c[0][1] for c in llm.calls if any("生成 SQL 时必须" in content for _, content in c)
        ]
        assert len(sqlSystems) == 2  # 首次 + 重试
        for system in sqlSystems:
            assert "SELECT SUM(QTY) FROM ZJTH.PRECEIPT" in system

    async def test_execution_retry_keeps_document_context(self, monkeypatch) -> None:
        """批 4 Task 4.1：回灌重试的 SQL prompt 仍带本轮计划阶段的文档依据块。"""
        from app.services import chat_service as chatServiceModule

        async def fakeDoc(session, user, subQuestion, question, *, entityKeys=None):
            return "供应商评分规则：A 级优先"

        monkeypatch.setattr(chatServiceModule, "_documentContextForPlan", fakeDoc)
        adapter = _FlakyAdapter([{"NAME": "A", "QTY": Decimal(10)}], failTimes=1)
        service, llm, _, _ = _buildService(adapter=adapter)

        await service.processMessage(_dto("各供应商的收货数量汇总"), _FakeSession())

        sqlSystems = [
            c[0][1] for c in llm.calls if any("生成 SQL 时必须" in content for _, content in c)
        ]
        assert len(sqlSystems) == 2  # 首次 + 重试
        for system in sqlSystems:
            assert "### 文档依据" in system
            assert "供应商评分规则：A 级优先" in system

    async def test_non_stream_paths_receive_user_for_document_context(
        self, monkeypatch
    ) -> None:
        """I1：非流式主路径必须把 user 透传到计划/答案阶段（不 monkeypatch
        `_documentContextForPlan`，走真实构建链，只替换检索层）。"""
        monkeypatch.setenv("CHAT_DOC_CONTEXT_SQL", "1")
        monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")

        async def fakeSearch(session, user, *, query, topK, entityKeys=None):
            return [
                SimpleNamespace(
                    title="采购询价管理制度",
                    snippet="供应商评分 A 级优先",
                    ref="DOC-1",
                )
            ]

        monkeypatch.setattr(
            "app.services.knowledge.document_search.searchProcurementDocuments",
            fakeSearch,
        )
        service, llm, _, _ = _buildService()
        user = CurrentUser(userId="u1", roles=("user",), dbUserId=1)

        await service.processMessage(
            _dto("各供应商的收货数量汇总"), _FakeSession(), user=user
        )

        planSystem = next(
            c[0][1] for c in llm.calls
            if any("解析为查询计划" in content for _, content in c)
        )
        assert "供应商评分 A 级优先" in planSystem

        answerUser = llm.calls[-1][1][1]
        assert "供应商评分 A 级优先" in answerUser

    async def test_non_stream_no_document_context_without_user(self) -> None:
        """未传 user ⇒ 非流式路径不构造文档依据（与改动前一致）。"""
        service, llm, _, _ = _buildService()

        await service.processMessage(_dto("各供应商的收货数量汇总"), _FakeSession())

        planSystem = next(
            c[0][1] for c in llm.calls
            if any("解析为查询计划" in content for _, content in c)
        )
        assert "### 文档依据" not in planSystem

    async def test_few_shot_truncates_overlong_sql(self) -> None:
        """1-2：过长的历史 SQL 示例被截断，避免无界放大输入 token。"""
        longSql = "SELECT " + "A," * 200 + "X FROM ZJTH.PRECEIPT"  # > 400 字符
        embedding = _FakeEmbeddingService(similarQueries=[
            SimpleNamespace(question="上月收货数量", sql=longSql, similarity=0.9),
        ])
        service, llm, _, _ = _buildService(embedding=embedding)
        await service.processMessage(_dto("各供应商的收货数量汇总"), _FakeSession())
        sqlSystem = next(
            c[0][1] for c in llm.calls if any("生成 SQL 时必须" in content for _, content in c)
        )
        assert "X FROM ZJTH.PRECEIPT" not in sqlSystem  # 尾部被截断
        assert "..." in sqlSystem  # 截断标记

    async def test_retries_sql_when_execution_fails_then_recovers(self) -> None:
        """1-3：首次执行报错 → 回灌错误重试一轮 → 重试执行成功并审计额外消耗。

        注：图表决策引擎对 selectedClasses=[] 的 KPI 走规则路径，不调图表 LLM
        （4-2 feat-token-cache 续：chart 阶段没有 LLM 调用），所以 LLM 调用序列为
        plan + sql（合并 1 条 nl2sql）→ sql_retry（第 2 条 nl2sql）→ answer。
        总消耗 = 30 + 15 + 15 = 60。chart 阶段的缺席由 chart_decision_engine
        套件覆盖（见 TestChartDecisionEngine）；本测试只证 SQL 重试 + 计量增量。
        """
        adapter = _FlakyAdapter(
            [{"NAME": "A", "QTY": Decimal(10)}], failTimes=1,
        )
        service, _, tokenUsage, _ = _buildService(adapter=adapter)
        response = await service.processMessage(_dto("收货数量"), _FakeSession())
        assert len(adapter.executedSqls) == 2  # 首次失败 + 重试成功
        assert "PRECEIPT" in (response.sql or "")
        # plan+sql 30 + sql_retry 15 + answer 15 = 60
        assert response.tokensUsed == 60
        assert [r["purpose"] for r in tokenUsage.records] == ["nl2sql", "nl2sql", "answer"]


class TestSessionContext:
    """会话上下文持久化 + Prompt 注入（5.2）（纯逻辑，无 IO）。"""

    async def test_answer_stage_omits_history_when_none(self) -> None:
        service, llm, _, _ = _buildService()
        await service.processMessage(_dto("本月销量"), _FakeSession())
        answerUser = llm.calls[-1][1][1]
        assert "查询结果" in answerUser
        assert "对话历史" not in answerUser

    async def test_falls_back_to_client_history_when_no_stored_messages(self) -> None:
        service, llm, _, _ = _buildService()
        dto = _dto("本月销量")
        dto.history = [
            HistoryMessage(role="user", content="上月销量"),
            HistoryMessage(role="assistant", content="上月销量为 1000"),
        ]
        await service.processMessage(dto, _FakeSession())
        systemContent = llm.calls[1][0][1]
        assert "以下是用户之前的对话历史" in systemContent
        assert "用户：上月销量" in systemContent
        assert "助手：上月销量为 1000" in systemContent

    async def test_skips_context_when_no_history(self) -> None:
        service, llm, _, _ = _buildService()
        await service.processMessage(_dto("本月销量"), _FakeSession())
        systemContent = llm.calls[1][0][1]
        assert "以下是用户之前的对话历史" not in systemContent


class TestContextPromptBudget:
    """H3：历史上下文按「单条上限 + 总量预算」收口（聊天上下文 5.2）。

    contextPrompt 会注入 plan / SQL / answer 各阶段的 prompt（见 _buildContextPrompt
    的调用点），一条超长答案或长 CTE 会被逐轮重复注入 —— 不设预算时，长轮次下
    每轮 prompt 成本线性膨胀。
    """

    def _service(self) -> ChatService:
        return _buildService()[0]

    @staticmethod
    def _historyMessage(role: str, content: str) -> HistoryMessage:
        return HistoryMessage(role=role, content=content)

    @pytest.mark.asyncio
    async def test_short_history_is_passed_through_unchanged(self) -> None:
        """预算内的短历史逐字保留（不得因加预算改变既有内容）。"""
        service = self._service()
        history = [
            self._historyMessage("user", "上月销量"),
            self._historyMessage("assistant", "上月销量为 1000"),
        ]
        text = await service._buildContextPrompt(_FakeSession(), "s1", history)
        assert text == "用户：上月销量\n助手：上月销量为 1000"

    @pytest.mark.asyncio
    async def test_long_history_stays_within_budget_and_keeps_newest(self) -> None:
        """长轮次：总量受预算约束，保留最新、丢弃最旧（追问依赖最新一轮）。"""
        import app.services.chat_service as chat_module

        service = self._service()
        history = [
            self._historyMessage(
                "user" if i % 2 == 0 else "assistant", f"msg{i}-" + "x" * 2000
            )
            for i in range(10)
        ]
        text = await service._buildContextPrompt(_FakeSession(), "s1", history)
        assert len(text) <= chat_module._CONTEXT_PROMPT_CHAR_BUDGET_DEFAULT
        assert "msg9" in text
        assert "msg0" not in text

    @pytest.mark.asyncio
    async def test_single_oversized_message_is_clipped(self) -> None:
        """单条超长消息自身被截断（带省略号），不把预算一个人吃光后再溢出。"""
        import app.services.chat_service as chat_module

        service = self._service()
        history = [self._historyMessage("assistant", "y" * 50000)]
        text = await service._buildContextPrompt(_FakeSession(), "s1", history)
        assert len(text) <= chat_module._CONTEXT_PROMPT_CHAR_BUDGET_DEFAULT
        assert text.endswith("...")

    @pytest.mark.asyncio
    async def test_over_budget_keeps_newest_round_even_with_tiny_budget(
        self, monkeypatch
    ) -> None:
        """预算被调得过小时也不清空历史：至少留最新一轮（否则追问直接失忆）。"""
        import app.services.chat_context as ctx_module

        monkeypatch.setattr(ctx_module, "_CONTEXT_PROMPT_CHAR_BUDGET_DEFAULT", 10)
        service = self._service()
        history = [
            self._historyMessage("user", "msg8-" + "x" * 300),
            self._historyMessage("assistant", "msg9-" + "x" * 300),
        ]
        text = await service._buildContextPrompt(_FakeSession(), "s1", history)
        assert "msg9" in text
        assert "msg8" not in text
        assert len(text) <= 10 + 3  # 只剩最新一块时也会被裁进预算（省略号 3 字符）

    @pytest.mark.asyncio
    async def test_oversized_sql_is_clipped_but_marker_kept(self) -> None:
        """服务端持久化轮次的历史 SQL 单独限量：正文被裁也要留住 SQL（REFINE 靠它）。"""
        import app.services.chat_service as chat_module
        from app.domain.models import SessionMessage

        # 注入顺序与真实查询一致（created_time desc → 新在前，_loadRecentRounds 再反转）
        rows = [
            SessionMessage(
                session_id="s1", role="assistant", content="上月的收货量如下",
                question=None, sql_generated="SELECT " + "c" * 9000,
            ),
            SessionMessage(
                session_id="s1", role="user", content="上月收货量",
                question="上月收货量", sql_generated=None,
            ),
        ]
        service = self._service()
        text = await service._buildContextPrompt(_StoredRoundsSession(rows), "s1", [])
        assert len(text) <= chat_module._CONTEXT_PROMPT_CHAR_BUDGET_DEFAULT
        assert "[SQL:" in text
        assert text.endswith("]")  # SQL 段整体被保留（内部被截断但括号闭合）

    @pytest.mark.asyncio
    async def test_clipping_is_logged(self, caplog) -> None:
        """裁剪可观测（丢的是用户上下文，不能静默）。"""
        service = self._service()
        history = [
            self._historyMessage("user", f"msg{i}-" + "x" * 2000) for i in range(10)
        ]
        with caplog.at_level(logging.INFO):
            await service._buildContextPrompt(_FakeSession(), "s1", history)
        assert "历史上下文按预算裁剪" in caplog.text


class _StoredRoundsSession:
    """只服务 _loadRecentRounds 的假会话：select(SessionMessage) 返回注入行。

    其他查询（如 system_config）返回空 —— 与 _FakeSession 同口径，不触真实库。
    """

    def __init__(self, rows: list) -> None:
        self._rows = rows

    async def execute(self, stmt):
        rows = self._rows

        class _Scalars:
            def all(self_inner) -> list:
                return list(rows)

        class _Result:
            def scalars(self_inner):
                return _Scalars()

            def scalar_one_or_none(self_inner):
                return None

        return _Result()


class TestUnanswerablePlan:
    """模型判定问题超出本体范围（计划 target=无法回答）时，流水线短路为友好回答。"""

    async def test_short_circuits_without_sql_generation_or_execution(self) -> None:
        service, llm, tokenUsage, adapter = _buildService(llm=_UnanswerablePipelineLlm())
        response = await service.processMessage(_dto("各业务线的销售额是多少？"), _FakeSession())
        # 不生成 SQL、不执行查询、不调用回答 LLM
        assert response.sql is None
        assert response.data is None
        assert response.chartType is None
        assert "无法回答" in response.answer
        assert len(llm.calls) == 1  # 仅计划阶段一次调用，SQL/图表/回答均跳过
        assert adapter.executedSql is None
        # 计划仍随响应下发（前端可展示"无法回答"原因）；计划 token 计入用量
        assert response.queryPlan is not None
        assert response.queryPlan["target"] == "无法回答"
        assert response.tokensUsed == 15
        assert response.cost > 0  # 计划阶段按实际服务模型计费
        assert [r["purpose"] for r in tokenUsage.records] == ["nl2sql"]

    async def test_fallback_served_plan_reports_fallback_model(self) -> None:
        """主模型在计划阶段失败 → fallback 生成无法回答计划：modelName 上报实际服务模型。"""
        primary = _config()
        fallback = LlmConfig(
            id=2,
            model_name="cheap-model",
            provider="openai",
            cost_per_1k_input=Decimal("0.0001"),
            cost_per_1k_output=Decimal("0.0002"),
        )
        service, _, tokenUsage, adapter = _buildService(
            router=_FakeRouter(primary, fallback=fallback),
            llm=_UnanswerablePipelineLlm(failForModel=primary.model_name),
        )
        response = await service.processMessage(_dto("各业务线的销售额是多少？"), _FakeSession())
        assert response.sql is None
        assert response.modelName == "cheap-model"  # 由实际服务的 fallback 模型
        assert adapter.executedSql is None
        assert [r["purpose"] for r in tokenUsage.records] == ["fallback_nl2sql", "nl2sql"]


class TestUnanswerableSuggestion:
    """4-2：不可回答建议（缺表/缺术语）推断逻辑。"""

    def _classes(self, properties: list[OntologyProperty] | None = None) -> list[OntologyClass]:
        return [
            OntologyClass(
                class_name="PRECEIPT", class_alias="收货单", source_table="PRECEIPT",
                properties=properties or [],
            )
        ]

    def test_missing_quoted_term_is_flagged(self) -> None:
        """问题引用本体里没有的术语 → 报缺术语，帮助用户定向修正。"""
        classes = self._classes(
            [OntologyProperty(property_name="AMOUNT", data_type="NUMBER", source_column="AMT_0")]
        )
        suggestion = _buildUnanswerableSuggestion("查询『应收账龄』的分布", classes)
        assert "应收账龄" in suggestion
        assert "未匹配到" in suggestion

    def test_known_term_not_flagged_as_missing(self) -> None:
        """命中本体表面词（含业务别名）的术语不误报缺失。"""
        classes = self._classes(
            [OntologyProperty(
                property_name="AMOUNT", data_type="NUMBER", source_column="AMT_0",
                business_aliases=["营业额"],
            )]
        )
        suggestion = _buildUnanswerableSuggestion("查询『营业额』", classes)
        assert "营业额" not in suggestion  # 命中别名，不误报
        assert "PRECEIPT" in suggestion  # 回退列举现有业务类

    def test_unquoted_latin_keywords_are_not_flagged(self) -> None:
        """未框定的拉丁/整句不做切分，不误报缺失（避免 SQL 关键字等噪音）。"""
        classes = self._classes(
            [OntologyProperty(property_name="AMOUNT", data_type="NUMBER", source_column="AMT_0")]
        )
        suggestion = _buildUnanswerableSuggestion("SELECT * FROM PRECEIPT", classes)
        assert "未匹配到" not in suggestion  # 无候选术语，走回退列举
        assert "可查询" in suggestion

    def test_available_classes_listed_when_no_candidates(self) -> None:
        """无候选术语（无法推断缺失）时列举现有业务类引导用户选题。"""
        suggestion = _buildUnanswerableSuggestion("各业务线的销售额是多少？", self._classes())
        assert "可查询" in suggestion
        assert "PRECEIPT" in suggestion

    def test_empty_ontology_returns_empty(self) -> None:
        """本体为空且无候选术语 → 返回空串，由调用方拼兜底引导。"""
        assert _buildUnanswerableSuggestion("你好", []) == ""


class TestDomainCommands:
    """DEFINE / MAP / METRIC 领域命令：调用本体 CRUD，不进入 NL2SQL 流水线。"""

    async def _build(
        self,
        classes: list[OntologyClass] | None = None,
        metrics: list[OntologyMetric] | None = None,
    ) -> tuple[ChatService, _FakeOntologyService, _FakeTokenUsage]:
        ontology = _FakeOntologyService(classes, metrics)
        tokenUsage = _FakeTokenUsage()
        service = ChatService(
            datasourceService=_FakeDatasourceService(_datasource()),
            ontologyService=ontology,
            modelRouterService=_FakeRouter(_config()),
            tokenUsageService=tokenUsage,
            embeddingService=_FakeEmbeddingService(),
            llmFactory=lambda config: _PipelineLlm(),
            adapterProvider=lambda datasourceId, ds: _FakeAdapter([]),
        )
        return service, ontology, tokenUsage

    async def test_define_metric_creates_and_replies(self) -> None:
        service, ontology, tokenUsage = await self._build()
        response = await service.processMessage(
            _dto("定义指标 销售额 = SUM(order.amount)"), _FakeSession(), user=_ADMIN_USER
        )
        assert response.intent == IntentType.DEFINE.value
        assert "销售额" in response.answer
        assert response.sql is None
        assert response.tokensUsed == 0
        assert tokenUsage.records == []
        assert len(ontology.createdMetrics) == 1
        assert ontology.createdMetrics[0].metric_name == "销售额"
        assert ontology.createdMetrics[0].formula == "SUM(order.amount)"

    async def test_define_without_formula_returns_usage_guide(self) -> None:
        service, ontology, _ = await self._build()
        response = await service.processMessage(
            _dto("定义指标"), _FakeSession(), user=_ADMIN_USER
        )
        assert response.intent == IntentType.DEFINE.value
        assert "格式" in response.answer
        assert ontology.createdMetrics == []

    async def test_metric_lists_existing_metrics(self) -> None:
        metric = OntologyMetric(
            id=1, metric_name="sales_amount", formula="SUM(amount)", agg_function="SUM"
        )
        service, _, _ = await self._build(metrics=[metric])
        response = await service.processMessage(_dto("有哪些指标"), _FakeSession())
        assert response.intent == IntentType.METRIC.value
        assert "sales_amount" in response.answer
        assert "SUM(amount)" in response.answer
        assert response.tokensUsed == 0

    async def test_metric_with_no_metrics(self) -> None:
        service, _, _ = await self._build()
        response = await service.processMessage(_dto("有哪些指标"), _FakeSession())
        assert response.intent == IntentType.METRIC.value
        assert "没有定义" in response.answer

    async def test_map_property_to_class(self) -> None:
        prop = OntologyProperty(id=10, class_id=1, property_name="customer_name", data_type="STRING")
        customer = OntologyClass(id=1, class_name="Customer", properties=[prop])
        order = OntologyClass(id=2, class_name="Order")
        service, ontology, _ = await self._build(classes=[customer, order])
        response = await service.processMessage(
            _dto("把 customer_name 映射到 Order"), _FakeSession(), user=_ADMIN_USER
        )
        assert response.intent == IntentType.MAP.value
        assert "customer_name" in response.answer
        assert len(ontology.updatedProperties) == 1
        propId, updateDto = ontology.updatedProperties[0]
        assert propId == 10
        assert updateDto.ref_class_id == 2
        assert updateDto.is_foreign_key is True

    async def test_map_matches_business_alias(self) -> None:
        """2-2：MAP 确定性匹配也认 business_aliases（"客户名称"→customer_name）。"""
        prop = OntologyProperty(
            id=10, class_id=1, property_name="customer_name",
            business_aliases=["客户名称", "客户"], data_type="STRING",
        )
        customer = OntologyClass(id=1, class_name="Customer", properties=[prop])
        order = OntologyClass(id=2, class_name="Order")
        service, ontology, _ = await self._build(classes=[customer, order])
        response = await service.processMessage(
            _dto("把 客户名称 映射到 Order"), _FakeSession(), user=_ADMIN_USER
        )
        assert response.intent == IntentType.MAP.value
        assert len(ontology.updatedProperties) == 1
        propId, updateDto = ontology.updatedProperties[0]
        assert propId == 10
        assert updateDto.ref_class_id == 2

    async def test_map_unknown_entity_replies_guidance(self) -> None:
        service, ontology, _ = await self._build()
        response = await service.processMessage(
            _dto("把 GHOST 映射到 Order"), _FakeSession(), user=_ADMIN_USER
        )
        assert response.intent == IntentType.MAP.value
        assert "未找到" in response.answer
        assert ontology.updatedProperties == []

    async def test_domain_command_has_no_extracted_entities(self) -> None:
        service, _, _ = await self._build(metrics=[OntologyMetric(id=1, metric_name="m", formula="SUM(x)")])
        response = await service.processMessage(_dto("有哪些指标"), _FakeSession())
        assert response.extractedEntities is None

    # ===== /define 创建类（Phase 5 斜杠指令）=====

    async def test_slash_define_creates_class_and_replies(self) -> None:
        service, ontology, tokenUsage = await self._build()
        response = await service.processMessage(
            _dto("/define 产品"), _FakeSession(), user=_ADMIN_USER
        )
        assert response.intent == IntentType.DEFINE.value
        assert "产品" in response.answer
        assert response.sql is None
        assert response.tokensUsed == 0
        assert len(ontology.createdClasses) == 1
        assert ontology.createdClasses[0].class_name == "产品"
        assert ontology.createdMetrics == []

    async def test_slash_define_with_alias_and_desc(self) -> None:
        service, ontology, _ = await self._build()
        response = await service.processMessage(
            _dto("/define 产品 alias=Product desc=销售商品"), _FakeSession(), user=_ADMIN_USER
        )
        assert response.intent == IntentType.DEFINE.value
        assert len(ontology.createdClasses) == 1
        assert ontology.createdClasses[0].class_name == "产品"
        assert ontology.createdClasses[0].class_alias == "Product"
        assert ontology.createdClasses[0].description == "销售商品"

    async def test_slash_metric_creates_metric(self) -> None:
        service, ontology, _ = await self._build()
        response = await service.processMessage(
            _dto("/metric 销售额 = SUM(order.amount)"), _FakeSession(), user=_ADMIN_USER
        )
        assert response.intent == IntentType.METRIC.value
        assert "销售额" in response.answer
        assert len(ontology.createdMetrics) == 1
        assert ontology.createdClasses == []

    async def test_slash_map_to_class(self) -> None:
        prop = OntologyProperty(id=10, class_id=1, property_name="customer_name", data_type="STRING")
        customer = OntologyClass(id=1, class_name="Customer", properties=[prop])
        order = OntologyClass(id=2, class_name="Order")
        service, ontology, _ = await self._build(classes=[customer, order])
        response = await service.processMessage(
            _dto("/map customer_name -> Order"), _FakeSession(), user=_ADMIN_USER
        )
        assert response.intent == IntentType.MAP.value
        assert "customer_name" in response.answer
        assert len(ontology.updatedProperties) == 1
        assert ontology.updatedProperties[0][1].ref_class_id == 2


# =============================================================================
# 会话亲和性（Phase 7）：ChatResponse.affinityStatus
# =============================================================================


class TestAffinityStatus:
    """会话亲和性：前 N 轮锁定模型，剩余轮数在响应中返回。

    - turnCount < N 且 lastModelId 有值 → 锁定（返回 AffinityStatus）
    - turnCount >= N 或 lastModelId 为 None → 解锁（返回 None）
    - 领域命令 / 闲聊不返回 affinityStatus
    """

    async def _buildWithAffinity(
        self,
        *,
        turnCount: int = 2,
        lastModelId: int | None = 1,
        affinityTurns: int = 3,
    ):
        tokenUsage = _FakeTokenUsage()
        tokenUsage.turnCount = turnCount
        tokenUsage.lastModelId = lastModelId
        service = ChatService(
            datasourceService=_FakeDatasourceService(_datasource()),
            ontologyService=_FakeOntologyService([]),
            modelRouterService=_FakeRouter(_config()),
            tokenUsageService=tokenUsage,
            embeddingService=_FakeEmbeddingService(),
            llmFactory=lambda config: _PipelineLlm(),
            adapterProvider=lambda datasourceId, ds: _FakeAdapter(_ROWS),
            affinityTurns=affinityTurns,
        )
        return service, tokenUsage

    async def test_query_returns_affinity_status_when_locked(self) -> None:
        """turnCount < N 且有 lastModelId：返回锁定状态 + 剩余轮数。"""
        service, _ = await self._buildWithAffinity(turnCount=1, lastModelId=1, affinityTurns=3)
        response = await service.processMessage(_dto("各供应商的收货数量汇总"), _FakeSession())
        assert response.affinityStatus is not None
        assert response.affinityStatus.lockedModel == "test-model"
        # remainingTurns = N - turnCount = 3 - 1 = 2
        assert response.affinityStatus.remainingTurns == 2

    async def test_query_returns_none_when_turn_count_exceeds_window(self) -> None:
        """turnCount >= N：解锁，不返回 affinityStatus。"""
        service, _ = await self._buildWithAffinity(turnCount=3, lastModelId=1, affinityTurns=3)
        response = await service.processMessage(_dto("各供应商的收货数量汇总"), _FakeSession())
        assert response.affinityStatus is None

    async def test_query_returns_none_when_no_prior_model(self) -> None:
        """首轮（lastModelId=None）：尚未建立亲和，不返回。"""
        service, _ = await self._buildWithAffinity(turnCount=0, lastModelId=None, affinityTurns=3)
        response = await service.processMessage(_dto("各供应商的收货数量汇总"), _FakeSession())
        assert response.affinityStatus is None

    async def test_chitchat_returns_no_affinity_status(self) -> None:
        """闲聊意图不返回 affinityStatus（未走模型路由）。"""
        service, _ = await self._buildWithAffinity(turnCount=1, lastModelId=1)
        response = await service.processMessage(_dto("你好"), _FakeSession())
        assert response.affinityStatus is None

    async def test_domain_command_returns_no_affinity_status(self) -> None:
        """领域命令不返回 affinityStatus（零 LLM 消耗）。"""
        ontology = _FakeOntologyService()
        tokenUsage = _FakeTokenUsage()
        tokenUsage.turnCount = 1
        tokenUsage.lastModelId = 1
        service = ChatService(
            datasourceService=_FakeDatasourceService(_datasource()),
            ontologyService=ontology,
            modelRouterService=_FakeRouter(_config()),
            tokenUsageService=tokenUsage,
            embeddingService=_FakeEmbeddingService(),
            llmFactory=lambda config: _PipelineLlm(),
            adapterProvider=lambda datasourceId, ds: _FakeAdapter([]),
            affinityTurns=3,
        )
        # 写命令走 admin 门禁；必须显式带用户，否则会短路在拒绝分支，
        # 断言就成了「拒绝响应也没有 affinityStatus」的假绿。
        response = await service.processMessage(
            _dto("/metric 销售额 = SUM(x)"), _FakeSession(), user=_ADMIN_USER
        )
        assert response.affinityStatus is None

    async def test_clarify_returns_affinity_status_when_locked(self) -> None:
        """CLARIFY 走模型路由，应返回 affinityStatus（设计：与查询意图同构）。"""
        service, _ = await self._buildWithAffinity(turnCount=1, lastModelId=1, affinityTurns=3)
        response = await service.processMessage(_dto("订单是什么意思"), _FakeSession())
        assert response.affinityStatus is not None
        assert response.affinityStatus.lockedModel == "test-model"


class TestBuildAnswerPrompt:
    """空结果提示优化：data=[] 时注入「可能未命中」提示，避免 answer LLM 误判为无数据。

    2026-09-18 feat-smart-data-summary：数据块从「前 N 行 JSON」改为结构化摘要
    （total + columns + numeric_stats + distinct_counts + samples.head/tail）。
    """

    def test_empty_data_injects_hint(self) -> None:
        prompt = ChatService._buildAnswerPrompt(
            "统计查询2025年采购量最多的10种物料的采购价格",
            "SELECT * FROM T WHERE 1=0",
            [],
        )
        assert "查询结果" in prompt
        # ⚠️ 2026-12-11（P0-06 17 红普查）：data_summary 走 wrapUntrusted ⇒
        # sanitizeForLlmPrompt 会把引号转义为 &quot;（**有意的** prompt 注入防御）。
        # 断言前先还原实体，钉住"JSON 语义在、只是被转义"这个契约。
        assert "\"total\": 0" in html.unescape(prompt)
        assert "未命中" in prompt
        assert "可能" in prompt

    def test_non_empty_data_omits_hint(self) -> None:
        prompt = ChatService._buildAnswerPrompt(
            "统计查询2025年采购量最多的10种物料的采购价格",
            "SELECT * FROM T",
            [{"物料编号": "A", "采购价格": 1.5}],
        )
        assert "未命中" not in prompt

    def test_hint_appears_after_result_block(self) -> None:
        prompt = ChatService._buildAnswerPrompt("问题", "SELECT 1", [])
        resultIdx = prompt.index("查询结果")
        hintIdx = prompt.index("未命中")
        assert hintIdx > resultIdx

    def test_summary_includes_total_and_columns(self) -> None:
        """结构化摘要必须含 total / columns / column_types 字段（LLM 才知道是啥数据）。"""
        import json
        prompt = ChatService._buildAnswerPrompt(
            "问题", "SELECT *", [{"供应商": "A", "数量": 1}, {"供应商": "B", "数量": 2}],
        )
        # data_summary 经 wrapUntrusted 转义（防注入）⇒ 解析前先还原实体
        prompt = html.unescape(prompt)
        # 摘要段以 `查询结果摘要（共` 开头
        assert "查询结果摘要（共 2 行）" in prompt
        # 摘要 JSON 段含 total / columns / column_types —— 用 raw_decode 处理嵌套 {}
        summaryStart = prompt.index("查询结果摘要（共")
        braceIdx = prompt.index("{", summaryStart)
        summaryObj, _ = json.JSONDecoder().raw_decode(prompt[braceIdx:])
        assert summaryObj["total"] == 2
        assert "供应商" in summaryObj["columns"]
        assert "数量" in summaryObj["columns"]

    def test_summary_includes_numeric_stats(self) -> None:
        """NUMBER 列进 numeric_stats，min/max/avg/sum 全有。"""
        import json
        prompt = ChatService._buildAnswerPrompt(
            "问题", "SELECT *",
            [{"数量": 10}, {"数量": 20}, {"数量": 30}],
        )
        prompt = html.unescape(prompt)  # data_summary 经 wrapUntrusted 转义
        braceIdx = prompt.index("{", prompt.index("查询结果摘要（共"))
        summaryObj, _ = json.JSONDecoder().raw_decode(prompt[braceIdx:])
        stats = summaryObj["numeric_stats"]["数量"]
        assert stats["min"] == 10
        assert stats["max"] == 30
        assert stats["sum"] == 60

    def test_summary_truncated_flag_for_large_data(self) -> None:
        """数据 > FULL_DATA_THRESHOLD 时 truncated=True；prompt 含「数据已截断」提示。"""
        from app.services.data_summary import FULL_DATA_THRESHOLD
        prompt = ChatService._buildAnswerPrompt(
            "问题", "SELECT *",
            [{"i": i} for i in range(FULL_DATA_THRESHOLD + 50)],
        )
        assert "数据已截断" in prompt

    def test_summary_not_truncated_for_small_data(self) -> None:
        prompt = ChatService._buildAnswerPrompt(
            "问题", "SELECT *", [{"i": 1}, {"i": 2}],
        )
        assert "数据已截断" not in prompt

    def test_summary_27_rows_not_truncated_v2(self) -> None:
        """v2 2026-09-18：27 行（小数据阈值内）不再 truncated → 用户真实场景 B125 不丢失。

        用户报告：当总行数 27（B019+B125+D1）时，旧实现 head[:5] + tail[-5:]
        把 B125 全部中间行丢了，LLM 答「B125 数据未在返回样本中展示」。
        修复：≤ FULL_DATA_THRESHOLD 行时 summarize_data 全量嵌入 samples.head。
        """
        import json
        rows = [{"供应商": f"S{i:03d}", "数量": i * 10} for i in range(27)]
        prompt = ChatService._buildAnswerPrompt(
            "问题", "SELECT *", rows,
        )
        assert "数据已截断" not in prompt
        prompt = html.unescape(prompt)  # data_summary 经 wrapUntrusted 转义
        # 摘要必须含全部 27 行（不是 5 + 5）
        braceIdx = prompt.index("{", prompt.index("查询结果摘要（共"))
        summaryObj, _ = json.JSONDecoder().raw_decode(prompt[braceIdx:])
        assert summaryObj["total"] == 27
        assert summaryObj["truncated"] is False
        assert len(summaryObj["samples"]["head"]) == 27
        # 第 15 行（中间位置）必须在 samples.head 里
        assert summaryObj["samples"]["head"][15]["供应商"] == "S015"

    def test_summary_over_threshold_truncated_v2(self) -> None:
        """v2 2026-09-18：> 100 行退回 head/tail 截断，prompt 含「数据已截断」。"""
        from app.services.data_summary import FULL_DATA_THRESHOLD
        rows = [{"i": i} for i in range(FULL_DATA_THRESHOLD + 50)]  # 150 行
        prompt = ChatService._buildAnswerPrompt("问题", "SELECT *", rows)
        assert "数据已截断" in prompt


class TestAnswerSystemPromptHardConstraint:
    """answer LLM system prompt 必须禁止反向追问（2026-08-17 真实回归）。

    即使单步路径漏判复合问题让 LLM 拿到"3 件事问题 + 1 件数据"，也不应让 answer
    LLM 输出"需要继续查询吗 / 是否需要进一步分析"这类拟人化追问。
    """

    def test_answer_prompt_forbids_reverse_questions(self) -> None:
        from app.services.chat_stream_output import _ANSWER_SYSTEM_PROMPT

        assert "禁止反向追问" in _ANSWER_SYSTEM_PROMPT
        assert "需要继续查询" in _ANSWER_SYSTEM_PROMPT or "继续查询吗" in _ANSWER_SYSTEM_PROMPT


class TestExplicitModelIdRejectsInactive:
    """显式 modelId 选取时必须拒绝已停用（is_active=False）的模型。

    Bug repro（2026-09-08 用户反馈）：大模型配置页停用的模型，在 AIChatService
    中仍可被显式选取并实际调用——_buildPipelineContext 只校验「存在」，
    未校验「启用」。修复后应抛 NotFoundError(MSG_MODEL_CONFIG_UNAVAILABLE)，
    该消息已声明「不存在或已禁用」语义。
    """

    async def test_rejects_inactive_model_when_user_specifies_modelId(self) -> None:
        from app.services.messages_zh import MSG_MODEL_CONFIG_UNAVAILABLE

        inactive = LlmConfig(
            id=99,
            model_name="disabled-model",
            provider="openai",
            cost_per_1k_input=Decimal("0.001"),
            cost_per_1k_output=Decimal("0.002"),
            is_active=False,
        )
        session = _FakeSession(modelConfigs=[inactive])
        service, _, _, _ = _buildService()
        dto = ChatRequest(
            sessionId="s1",
            question="各供应商的收货数量汇总",
            datasourceId=1,
            modelId=99,
        )
        with pytest.raises(NotFoundError) as excInfo:
            await service.processMessage(dto, session)
        # 复用既有消息「指定的模型配置 {id} 不存在或已禁用」——id 必须出现，禁用语义也必须出现
        assert str(excInfo.value) == MSG_MODEL_CONFIG_UNAVAILABLE.format(id=99)

    async def test_rejects_unknown_modelId_when_user_specifies_modelId(self) -> None:
        """显式 modelId 指向不存在的 id 时同样拒绝（覆盖 selected is None 分支）。"""
        from app.services.messages_zh import MSG_MODEL_CONFIG_UNAVAILABLE

        existing = LlmConfig(
            id=99,
            model_name="any-model",
            provider="openai",
            cost_per_1k_input=Decimal("0.001"),
            cost_per_1k_output=Decimal("0.002"),
            is_active=True,
        )
        session = _FakeSession(modelConfigs=[existing])
        service, _, _, _ = _buildService()
        dto = ChatRequest(
            sessionId="s1",
            question="各供应商的收货数量汇总",
            datasourceId=1,
            modelId=999,  # 不存在的 id
        )
        with pytest.raises(NotFoundError) as excInfo:
            await service.processMessage(dto, session)
        assert str(excInfo.value) == MSG_MODEL_CONFIG_UNAVAILABLE.format(id=999)

    async def test_accepts_active_model_when_user_specifies_modelId(self) -> None:
        """回归保护：合法（is_active=True）显式选择应正常进入流水线。"""
        active = LlmConfig(
            id=1,
            model_name="test-model",
            provider="openai",
            cost_per_1k_input=Decimal("0.001"),
            cost_per_1k_output=Decimal("0.002"),
            is_active=True,
        )
        session = _FakeSession(modelConfigs=[active])
        service, llm, _, _ = _buildService()
        dto = ChatRequest(
            sessionId="s1",
            question="各供应商的收货数量汇总",
            datasourceId=1,
            modelId=1,
        )
        response = await service.processMessage(dto, session)
        assert response.intent == IntentType.QUERY.value
        assert response.modelName == "test-model"
        assert len(llm.calls) == 4  # 完整流水线：计划 + SQL + 图表 + 回答


class TestChatL1Routing:
    """Phase 1.4：L1 KPI 语义匹配路由单元测试。

    使用 patch mock _buildL1Response，验证：
    - L1 命中时 skip LLM（llm.calls == []）
    - L1 不命中时进入 LLM 流水线（llm.calls >= 1）
    - L1 异常时降级到 LLM 流水线
    """

    async def test_l1_hit_skips_llm(self) -> None:
        """L1 命中时 processMessage 跳过 LLM 调用（llm.calls == []）。"""
        from app.domain.schemas import ChatResponse
        from app.services.kpi_semantic_match_service import KpiMatchResult

        hit = KpiMatchResult(code="TEST_KPI", confidence=0.95)
        fake_l1_resp = ChatResponse(
            answer="指标「测试指标」",
            intent="l1_match",
            kpi_code="TEST_KPI",
            kpi_name="测试指标",
            confidence=0.95,
            tokensUsed=0,
            cost=0.0,
        )

        class _FakeKpiMatcher:
            async def match(self, question: str) -> KpiMatchResult | None:
                return hit

        service, llm, _, _ = _buildService()
        service._kpiMatcher = _FakeKpiMatcher()  # type: ignore[assignment]

        # patch _buildL1Response 直接返回假 L1 响应
        with patch.object(service, "_buildL1Response", return_value=fake_l1_resp):
            response = await service.processMessage(_dto("测试 KPI"), _FakeSession())

        assert response.intent == "l1_match"
        assert response.kpi_code == "TEST_KPI"  # type: ignore[attr-defined]
        assert response.tokensUsed == 0
        assert llm.calls == []  # LLM 未被调用

    async def test_l1_miss_proceeds_to_llm(self) -> None:
        """L1 不命中时正常进入 LLM 流水线（llm.calls >= 1）。"""

        class _FakeKpiMatcher:
            async def match(self, question: str) -> KpiMatchResult | None:
                return None  # 不命中

        service, llm, _, _ = _buildService()
        service._kpiMatcher = _FakeKpiMatcher()  # type: ignore[assignment]

        response = await service.processMessage(_dto("各供应商的收货数量汇总"), _FakeSession())
        assert response.intent == IntentType.QUERY.value
        assert len(llm.calls) >= 1  # LLM 被调用了

    async def test_l1_exception_falls_back_to_llm(self) -> None:
        """L1 match 抛异常时降级到 LLM 流水线，不抛 500。"""

        class _FaultyKpiMatcher:
            async def match(self, question: str) -> KpiMatchResult | None:
                raise RuntimeError("cache unavailable")

        service, llm, _, _ = _buildService()
        service._kpiMatcher = _FaultyKpiMatcher()  # type: ignore[assignment]

        response = await service.processMessage(_dto("各供应商的收货数量汇总"), _FakeSession())
        # 降级到 LLM，流水线继续，不抛异常
        assert response.intent == IntentType.QUERY.value
        assert len(llm.calls) >= 1




# =============================================================================
# 类召回扩边（1-hop JOIN 邻接）
#
# 背景：「供应商供货量最大，供了什么物料」召回命中 Receipt(收货单) 但明细表
# ReceiptDetail 落榜 → schema 里没有明细类 → LLM 编造类名，校验必拒。
# 头表/明细表/名称主表是成对使用的，召回后需沿 JOIN 目录自动扩边。
# =============================================================================


def _join(source: int, target: int) -> OntologyJoin:
    return OntologyJoin(
        source_class_id=source,
        source_columns=[f"C{source}"],
        target_class_id=target,
        target_columns=[f"C{target}"],
        join_key=f"{source}|C{source}->{target}|C{target}",
    )


class TestClassFilterJoinExpansion:
    def _service(self, classes, *, hits, joins):
        ontology = _FakeOntologyService(
            classes, searchHits=[SimpleNamespace(id=i) for i in hits], joins=joins
        )
        return _buildService(ontology=ontology)[0]

    @pytest.mark.asyncio
    async def test_expands_join_neighbor_of_hit(self) -> None:
        """命中 Receipt(2) → 1-hop 扩边带上明细类 ReceiptDetail(3)。"""
        classes = [
            OntologyClass(id=i, class_name=f"C{i}", class_alias=None, description=None,
                          source_table=f"T{i}", properties=[])
            for i in (1, 2, 3)
        ]
        service = self._service(classes, hits=[2], joins=[_join(2, 3)])
        result, recall = await service._selectRelevantClasses(_FakeSession(), "供货量", classes)
        assert sorted(c.id for c in result) == [2, 3]
        assert result[0].id == 2  # 命中类在前

    @pytest.mark.asyncio
    async def test_expansion_is_bidirectional_and_no_duplicates(self) -> None:
        """明细命中 → 头表/主表也要带上；双向边不产生重复。"""
        classes = [
            OntologyClass(id=i, class_name=f"C{i}", class_alias=None, description=None,
                          source_table=f"T{i}", properties=[])
            for i in (1, 2, 3)
        ]
        service = self._service(classes, hits=[3], joins=[_join(2, 3)])
        result, recall = await service._selectRelevantClasses(_FakeSession(), "供货量", classes)
        assert sorted(c.id for c in result) == [2, 3]

    @pytest.mark.asyncio
    async def test_expansion_skips_neighbors_outside_all_classes(self) -> None:
        """JOIN 邻接指向软删/不存在类时跳过，不报错。"""
        classes = [
            OntologyClass(id=2, class_name="C2", class_alias=None, description=None,
                          source_table="T2", properties=[])
        ]
        service = self._service(classes, hits=[2], joins=[_join(2, 999)])
        result, recall = await service._selectRelevantClasses(_FakeSession(), "供货量", classes)
        assert [c.id for c in result] == [2]

    @pytest.mark.asyncio
    async def test_expansion_capped_at_max_classes(self) -> None:
        """扩边受总量上限约束，防止 schema 文本被撑爆。"""
        import app.services.chat_service as chat_module

        cap = chat_module._CLASS_FILTER_MAX_CLASSES_DEFAULT
        classes = [
            OntologyClass(id=i, class_name=f"C{i}", class_alias=None, description=None,
                          source_table=f"T{i}", properties=[])
            for i in range(1, cap + 10)
        ]
        # 命中 1 个类，其邻居铺满整个上限
        service = self._service(
            classes, hits=[1], joins=[_join(1, i) for i in range(2, cap + 10)]
        )
        result, recall = await service._selectRelevantClasses(_FakeSession(), "供货量", classes)
        assert len(result) == cap
        assert result[0].id == 1

    @pytest.mark.asyncio
    async def test_join_load_failure_returns_hits_only(self) -> None:
        """JOIN 目录加载失败 → 退化为纯召回结果（不扩边、不报错）。"""
        classes = [
            OntologyClass(id=i, class_name=f"C{i}", class_alias=None, description=None,
                          source_table=f"T{i}", properties=[])
            for i in (1, 2, 3)
        ]
        ontology = _FakeOntologyService(
            classes, searchHits=[SimpleNamespace(id=2)], joins=[]
        )
        async def boom(session):
            raise RuntimeError("join 目录不可用")
        ontology.listJoins = boom
        service = _buildService(ontology=ontology)[0]
        result, recall = await service._selectRelevantClasses(_FakeSession(), "供货量", classes)
        assert [c.id for c in result] == [2]


# =============================================================================
# 类召回扩边：跳过 ODS 业务表邻居（feat-ontology-recall-pruning step C）
#
# 背景：96 个 ontology_class 中 27 对 ODS 业务表与 DWD 明细表同名；
# ReceiptDetail 的 1-hop 邻居 7+ 个全是 ODS_*，扩边必触 30 上限。
# 修复：扩边时按 source_table 前缀过滤，ODS_* 业务表邻居不进入 schema
# （DIM/DWD/ADS/DWS/ETL 保留）。source_table 命名约定 100% 一致，
# 无需 DB 层字段。
# =============================================================================


class TestClassFilterExpansionSkipOds:
    """_expandByJoinNeighbors 按 source_table 前缀过滤 ODS_* 业务表邻居。"""

    def _cls(self, cid: int, src: str) -> OntologyClass:
        return OntologyClass(
            id=cid, class_name=f"C{cid}", class_alias=None, description=None,
            source_table=src, properties=[],
        )

    def _service(self, classes, *, hits, joins):
        ontology = _FakeOntologyService(
            classes, searchHits=[SimpleNamespace(id=i) for i in hits], joins=joins
        )
        return _buildService(ontology=ontology)[0]

    @pytest.mark.asyncio
    async def test_skips_ods_business_table_neighbors(self) -> None:
        """命中 ReceiptDetail(2 ODS) → ODS 邻居(3 ODS) 跳过，DWD 邻居(4 DWD) 保留。

        模拟真实场景：ReceiptDetail 的 1-hop 邻居既有 ODS 业务表
        （Receipt/ODS_PRECEIPT）也有 DWD 明细（DWD_GOODS_RECEIPT_LINE）。
        扩边后 schema 应只包含 DWD 层邻居。

        2026-09-19 ODS_BPARTNER 事故后：召回入口 hits 同样过滤 ODS 业务表
        （TestClassFilterHitSkipOds），命中本身也只保留非 ODS；扩边语义保持：
        邻居里的 ODS 业务表继续跳过。命中改为 DWD_RECEIPT_DETAIL 以匹配新策略。
        """
        classes = [
            self._cls(2, "DWD_RECEIPT_DETAIL"),  # ReceiptDetail 命中（DWD）
            self._cls(3, "ODS_PRECEIPT"),    # Receipt（ODS，业务表）
            self._cls(4, "DWD_GOODS_RECEIPT_LINE"),  # DWD 明细（保留）
        ]
        service = self._service(classes, hits=[2], joins=[_join(2, 3), _join(2, 4)])
        result, recall = await service._selectRelevantClasses(
            _FakeSession(), "供货量", classes,
        )
        ids = [c.id for c in result]
        assert 2 in ids  # 命中类保留
        assert 4 in ids  # DWD 邻居保留
        assert 3 not in ids  # ODS 邻居跳过

    @pytest.mark.asyncio
    async def test_keeps_ads_neighbors(self) -> None:
        """ADS 视图邻居不跳过（黄金路径必保留）。"""
        classes = [
            self._cls(2, "DWD_GOODS_RECEIPT_LINE"),  # 命中
            self._cls(3, "ADS_SUPPLIER_ORDER_DETAIL"),  # ADS 黄金路径
            self._cls(4, "DIM_SUPPLIER"),  # 维度表
        ]
        service = self._service(classes, hits=[2], joins=[_join(2, 3), _join(2, 4)])
        result, _ = await service._selectRelevantClasses(
            _FakeSession(), "供货量", classes,
        )
        ids = [c.id for c in result]
        assert 3 in ids  # ADS 邻居保留
        assert 4 in ids  # DIM 邻居保留

    @pytest.mark.asyncio
    async def test_keeps_dws_neighbors(self) -> None:
        """DWS 月度汇总层邻居保留。"""
        classes = [
            self._cls(2, "ADS_SUPPLIER_360"),       # 命中
            self._cls(3, "DWS_SUPPLIER_DELIVERY_MONTHLY"),  # DWS 汇总
        ]
        service = self._service(classes, hits=[2], joins=[_join(2, 3)])
        result, _ = await service._selectRelevantClasses(
            _FakeSession(), "供货量", classes,
        )
        assert [c.id for c in result] == [2, 3]

    @pytest.mark.asyncio
    async def test_skipped_ods_neighbors_log_count(self) -> None:
        """5 个 ODS 邻居 + 1 个 DWD 邻居：扩边后只命中 + DWD 进 schema。

        不严格断言日志内容（避免 caplog 复杂），只断言行为：跳过后
        result 不含 ODS 类。命中改成 DWD 以匹配召回层过滤策略（2026-09-19）。
        """
        classes = [
            self._cls(2, "DWD_RECEIPT_DETAIL"),  # 命中（DWD）
        ]
        for i in range(3, 8):  # ODS 业务表邻居 3-7
            classes.append(self._cls(i, f"ODS_T{i}"))
        classes.append(self._cls(8, "DWD_T8"))  # DWD 邻居

        joins = [_join(2, i) for i in range(3, 9)]
        service = self._service(classes, hits=[2], joins=joins)
        result, _ = await service._selectRelevantClasses(
            _FakeSession(), "供货量", classes,
        )
        ids = [c.id for c in result]
        # 仅命中 + DWD 邻居进 schema，5 个 ODS 全跳过
        assert ids == [2, 8]


# =============================================================================
# 类召回 ADS 加权（feat-ontology-recall-pruning step D）
#
# 背景：用户问「供货量占比/top3」时 ADS 黄金路径（ADS_SUPPLIER_360 /
# ADS_SUPPLIER_ORDER_DETAIL）应优先召回，但 Milvus 向量距离排序不感知
# 应用层语义价值，ADS 可能被同名 ODS 业务表挤到 top15 之外。
# 修复：召回结果按 source_table 前缀判层，ADS_* 类 score 乘以加权系数
# （system_config.ADS_RECALL_WEIGHT，默认 1.5）后重排，让 ADS 挤进 top。
# =============================================================================


class TestSearchByKeywordAdsWeighting:
    """_selectRelevantClasses 按 ADS 层加权并重排命中。"""

    def _cls(self, cid: int, src: str) -> OntologyClass:
        return OntologyClass(
            id=cid, class_name=f"C{cid}", class_alias=None, description=None,
            source_table=src, properties=[],
        )

    def _hit(self, cid: int, score: float) -> SimpleNamespace:
        return SimpleNamespace(id=cid, score=score, type="class")

    def _service(self, classes, hits):
        ontology = _FakeOntologyService(
            classes, searchHits=hits, joins=[]
        )
        return _buildService(ontology=ontology)[0]

    @pytest.mark.asyncio
    async def test_ads_class_score_multiplied(self) -> None:
        """ADS 类命中 score × 1.5（默认权重）。"""
        classes = [
            self._cls(29, "ADS_SUPPLIER_ORDER_DETAIL"),
            self._cls(14, "DWD_RECEIPT_DETAIL"),
        ]
        hits = [self._hit(14, 0.78), self._hit(29, 0.72)]
        service = self._service(classes, hits)
        result, _ = await service._selectRelevantClasses(
            _FakeSession(), "供货量", classes,
        )
        # ADS 加权后（0.72 × 1.5 = 1.08）应排第一；非 ADS（0.78）排第二
        assert [c.id for c in result] == [29, 14]

    @pytest.mark.asyncio
    async def test_non_ads_class_score_unchanged(self) -> None:
        """非 ADS 类 score 不变。"""
        classes = [
            self._cls(14, "DWD_RECEIPT_DETAIL"),
            self._cls(46, "DWD_MATERIAL"),
        ]
        # DWD 比 ODS 原始 score 高
        hits = [self._hit(14, 0.78), self._hit(46, 0.85)]
        service = self._service(classes, hits)
        result, _ = await service._selectRelevantClasses(
            _FakeSession(), "供货量", classes,
        )
        # DWD 不加权但 score 本就高，排序不变
        assert [c.id for c in result] == [46, 14]

    @pytest.mark.asyncio
    async def test_ads_class_ranks_higher_after_rerank(self) -> None:
        """ADS L2 距离大但加权后挤进 top。"""
        classes = [
            self._cls(29, "ADS_SUPPLIER_ORDER_DETAIL"),  # ADS
            self._cls(14, "DWD_RECEIPT_DETAIL"),  # DWD
            self._cls(46, "DWD_MATERIAL"),                 # DWD
            self._cls(13, "DWD_RECEIPT"),  # DWD
        ]
        # ADS 原始分最低（0.55），但加权后 0.55 × 1.5 = 0.825，挤到 ODS 中间
        hits = [
            self._hit(14, 0.78),
            self._hit(13, 0.76),
            self._hit(46, 0.65),
            self._hit(29, 0.55),  # ADS 原始分最低
        ]
        service = self._service(classes, hits)
        result, _ = await service._selectRelevantClasses(
            _FakeSession(), "供货量", classes,
        )
        # ADS 加权 0.825 应排第 2（仅 DWD_MATERIAL 的 0.65 不加权更高？算错）
        # 实际排序：DWD=0.65, ODS_PRECEIPTD=0.78, ADS=0.825, ODS_PRECEIPT=0.76
        # 重排后：DWD(0.65), ODS_PRECEIPT(0.76), ODS_PRECEIPTD(0.78), ADS(0.825)
        ids = [c.id for c in result]
        # ADS 原始分最低（0.55），加权后 0.55 × 1.5 = 0.825，超过所有
        # ODS/DWD 原始分 → 排第一
        ids = [c.id for c in result]
        assert ids == [29, 14, 13, 46]

    @pytest.mark.asyncio
    async def test_weight_from_system_config_db_value(self) -> None:
        """DB ADS_RECALL_WEIGHT=2.5 → 加权 2.5 倍。"""
        classes = [
            self._cls(29, "ADS_SUPPLIER_ORDER_DETAIL"),
            self._cls(14, "DWD_RECEIPT_DETAIL"),
        ]
        hits = [self._hit(14, 0.78), self._hit(29, 0.40)]
        service = self._service(classes, hits)

        sentinel = {"value": "2.5"}

        class _FakeSessionRead2_5:
            async def execute(self, stmt):
                key = (
                    getattr(stmt, "_bindparams", None)  # 不一定有
                    or ""
                )
                # 简单实现：只要查到 ADS_RECALL_WEIGHT 就返 2.5
                class _R:
                    def scalar_one_or_none(self_inner):
                        return sentinel["value"]
                return _R()

        # weight=2.5: ADS 0.40 × 2.5 = 1.00 > 0.78 → ADS 排第一
        result, _ = await service._selectRelevantClasses(
            _FakeSessionRead2_5(), "供货量", classes,
        )
        assert [c.id for c in result] == [29, 14]

    @pytest.mark.asyncio
    async def test_weight_falls_back_to_default_on_missing(self) -> None:
        """DB 缺席 / 格式错 → 返默认 1.5，不阻断主链路。"""
        from app.services.chat_service import ChatService

        svc = object.__new__(ChatService)

        for bad_raw in [None, "", "not-a-float", "  "]:
            class _FakeSession:
                async def execute(self, stmt):
                    class _R:
                        def scalar_one_or_none(self_inner):
                            return bad_raw
                    return _R()

            got = await svc._getAdsRecallWeight(_FakeSession())
            assert got == 1.5, f"raw={bad_raw!r} got={got}"


# =============================================================================
# 类召回诊断（classRecall）
#
# 背景：类库增长后固定窗口（topK=15 + 扩边 30）会出现召回漏选/截断；
# 诊断信息随响应透出，前端在截断/降级时向用户提示，避免"看起来正常但
# schema 缺表"的静默失败。字段语义见 Harness/wiki/nl2sql-engine.md。
# =============================================================================


class TestClassRecallDiagnostics:
    def _classes(self, *ids: int) -> list[OntologyClass]:
        return [
            OntologyClass(id=i, class_name=f"C{i}", class_alias=None, description=None,
                          source_table=f"T{i}", properties=[])
            for i in ids
        ]

    def _service(self, classes, *, hits=None, joins=None):
        ontology = _FakeOntologyService(
            classes,
            searchHits=[SimpleNamespace(id=i) for i in (hits or [])],
            joins=joins or [],
        )
        return _buildService(ontology=ontology)[0]

    @pytest.mark.asyncio
    async def test_recall_mode_when_no_expansion(self) -> None:
        """纯召回（无邻居可扩）：mode=recall，计数如实。"""
        classes = self._classes(1, 2)
        service = self._service(classes, hits=[2])
        result, recall = await service._selectRelevantClasses(
            _FakeSession(), "供货量", classes
        )
        assert [c.id for c in result] == [2]
        assert recall.mode == "recall"
        assert recall.hitCount == 1
        assert recall.classCount == 1
        assert recall.truncated is False

    @pytest.mark.asyncio
    async def test_expanded_mode_without_truncation(self) -> None:
        """扩边发生且未触顶：mode=expanded，truncated=False。"""
        classes = self._classes(1, 2, 3)
        service = self._service(classes, hits=[2], joins=[_join(2, 3)])
        result, recall = await service._selectRelevantClasses(
            _FakeSession(), "供货量", classes
        )
        assert sorted(c.id for c in result) == [2, 3]
        assert recall.mode == "expanded"
        assert recall.hitCount == 1
        assert recall.classCount == 2
        assert recall.truncated is False

    @pytest.mark.asyncio
    async def test_truncated_flag_when_cap_reached(self) -> None:
        """扩边触顶：truncated=True，classCount=上限。"""
        import app.services.chat_service as chat_module

        cap = chat_module._CLASS_FILTER_MAX_CLASSES_DEFAULT
        classes = self._classes(*range(1, cap + 10))
        service = self._service(
            classes, hits=[1], joins=[_join(1, i) for i in range(2, cap + 10)]
        )
        result, recall = await service._selectRelevantClasses(
            _FakeSession(), "供货量", classes
        )
        assert len(result) == cap
        assert recall.mode == "expanded"
        assert recall.classCount == cap
        assert recall.truncated is True

    @pytest.mark.asyncio
    async def test_fallback_on_search_error(self) -> None:
        """检索抛错回退全量：mode=fallback，hitCount=0，classCount=全量。"""
        class _BoomSearchOntology(_FakeOntologyService):
            async def searchByKeyword(
                self, query, *, topK=5, typeFilter=None, classOntologyIds=None
            ) -> list:
                raise RuntimeError("Milvus 不可用")

        classes = self._classes(1, 2)
        service = _buildService(ontology=_BoomSearchOntology(classes))[0]
        result, recall = await service._selectRelevantClasses(
            _FakeSession(), "供货量", classes
        )
        assert len(result) == 2
        assert recall.mode == "fallback"
        assert recall.hitCount == 0
        assert recall.classCount == 2
        assert recall.truncated is False

    @pytest.mark.asyncio
    async def test_get_class_filter_max_classes_uses_db_value(self) -> None:
        """_getClassFilterMaxClasses 读 system_config；admin 改值后立即对新问句生效。"""
        from app.services.chat_service import ChatService
        svc = object.__new__(ChatService)  # 绕开 __init__，只测 helper
        # mock session：返回 "50"
        sentinel_value = {"value": "50"}

        class _FakeSessionRead50:
            async def execute(self, stmt):
                class _R:
                    def scalar_one_or_none(self_inner):
                        return sentinel_value["value"]
                return _R()

        assert await svc._getClassFilterMaxClasses(_FakeSessionRead50()) == 50

    @pytest.mark.asyncio
    async def test_get_class_filter_max_classes_falls_back_on_missing(self) -> None:
        """system_config 行缺席/为 NULL/格式错 → 返 _DEFAULT，不阻断主链路。"""
        from app.services.chat_service import ChatService
        svc = object.__new__(ChatService)

        for bad_raw in [None, "", "not-an-int", "   "]:
            class _FakeSession:
                async def execute(self, stmt):
                    class _R:
                        def scalar_one_or_none(self_inner):
                            return bad_raw
                    return _R()

            got = await svc._getClassFilterMaxClasses(_FakeSession())
            assert got == 30, f"raw={bad_raw!r} got={got}"

    @pytest.mark.asyncio
    async def test_get_class_filter_max_classes_falls_back_on_db_error(self) -> None:
        """DB 不可用（表缺失、连接断）→ 返 _DEFAULT（与 _isL4AgentLoopEnabled 同口径）。"""
        from app.services.chat_service import ChatService
        svc = object.__new__(ChatService)

        class _FakeSessionBoom:
            async def execute(self, stmt):
                raise RuntimeError("UndefinedTableError: system_config")

        assert await svc._getClassFilterMaxClasses(_FakeSessionBoom()) == 30

    @pytest.mark.asyncio
    async def test_get_class_filter_max_classes_rejects_non_positive(self) -> None:
        """0/负数视同非法值 → 返默认。

        非正值不是「截得很狠」而是静默失效：`ranked[:0]`/`ranked[:-5]` 会返回空或
        「除末位以外全部」，truncated 判定（len > max）同时失真 —— 上限是 H5 降级
        路径与正常裁剪共用的唯一闸门，admin 填错不能让闸门消失。
        """
        from app.services.chat_service import ChatService
        svc = object.__new__(ChatService)

        def _sessionReturning(raw: str):
            class _Session:
                async def execute(self, stmt):
                    class _R:
                        def scalar_one_or_none(self_inner):
                            return raw

                    return _R()

            return _Session()

        for bad_raw in ("0", "-5"):
            got = await svc._getClassFilterMaxClasses(_sessionReturning(bad_raw))
            assert got == 30, f"raw={bad_raw!r} got={got}"

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "getter,default",
        [
            ("_getClassFilterTopK", 15),
            ("_getContextContentSegmentLimit", 500),
            ("_getContextSqlSegmentLimit", 500),
            ("_getContextPromptCharBudget", 4000),
            ("_getFewShotTopK", 3),
            ("_getFewShotExampleLimit", 400),
            ("_getStateHistoryFieldLimit", 500),
        ],
    )
    async def test_int_config_getter_uses_db_value(self, getter: str, default: int) -> None:
        """魔数治理（Phase 2）：int getter 读 system_config，admin 改值后立即生效。"""
        from app.services.chat_service import ChatService
        svc = object.__new__(ChatService)
        sentinel = {"value": "42"}

        class _FakeSessionRead42:
            async def execute(self, stmt):
                class _R:
                    def scalar_one_or_none(self_inner):
                        return sentinel["value"]
                return _R()

        assert await getattr(svc, getter)(_FakeSessionRead42()) == 42

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "getter,default",
        [
            ("_getClassFilterTopK", 15),
            ("_getContextContentSegmentLimit", 500),
            ("_getContextSqlSegmentLimit", 500),
            ("_getContextPromptCharBudget", 4000),
            ("_getFewShotTopK", 3),
            ("_getFewShotExampleLimit", 400),
            ("_getStateHistoryFieldLimit", 500),
        ],
    )
    async def test_int_config_getter_falls_back_on_missing_or_invalid(
        self, getter: str, default: int
    ) -> None:
        """魔数治理（Phase 2）：缺席/NULL/格式错/非正 → 返 _DEFAULT，不阻断主链路。"""
        from app.services.chat_service import ChatService
        svc = object.__new__(ChatService)
        for bad_raw in [None, "", "not-an-int", "   ", "0", "-5"]:
            class _FakeSession:
                async def execute(self, stmt):
                    class _R:
                        def scalar_one_or_none(self_inner):
                            return bad_raw
                    return _R()
            got = await getattr(svc, getter)(_FakeSession())
            assert got == default, f"{getter} raw={bad_raw!r} got={got}"

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "getter,default",
        [
            ("_getClassFilterTopK", 15),
            ("_getClassFilterHitMatchMin", 0.5),
            ("_getContextContentSegmentLimit", 500),
            ("_getContextSqlSegmentLimit", 500),
            ("_getContextPromptCharBudget", 4000),
            ("_getFewShotTopK", 3),
            ("_getFewShotSimilarityMin", 0.6),
            ("_getFewShotExampleLimit", 400),
            ("_getStateHistoryFieldLimit", 500),
        ],
    )
    async def test_config_getter_falls_back_on_db_error(
        self, getter: str, default: float
    ) -> None:
        """魔数治理（Phase 2）：DB 不可用（表缺失/连接断）→ 返 _DEFAULT。"""
        from app.services.chat_service import ChatService
        svc = object.__new__(ChatService)

        class _FakeSessionBoom:
            async def execute(self, stmt):
                raise RuntimeError("UndefinedTableError: system_config")

        assert await getattr(svc, getter)(_FakeSessionBoom()) == default

    @pytest.mark.asyncio
    async def test_float_config_getter_hit_match_min(self) -> None:
        """魔数治理（Phase 2）：float getter 读 system_config；0.0 是合法值（恒不告警）。"""
        from app.services.chat_service import ChatService
        svc = object.__new__(ChatService)

        def _sessionReturning(raw: str):
            class _Session:
                async def execute(self, stmt):
                    class _R:
                        def scalar_one_or_none(self_inner):
                            return raw
                    return _R()
            return _Session()

        assert await svc._getClassFilterHitMatchMin(_sessionReturning("2.5")) == 2.5
        assert await svc._getClassFilterHitMatchMin(_sessionReturning("0.0")) == 0.0
        assert await svc._getClassFilterHitMatchMin(_sessionReturning("not-a-float")) == 0.5
        assert await svc._getClassFilterHitMatchMin(_sessionReturning(None)) == 0.5

    @pytest.mark.asyncio
    async def test_float_config_getter_few_shot_similarity_min(self) -> None:
        """魔数治理（Phase 2）：float getter 读 system_config；0.0 合法（关闭过滤不告警）。"""
        from app.services.chat_service import ChatService
        svc = object.__new__(ChatService)

        def _sessionReturning(raw):
            class _Session:
                async def execute(self, stmt):
                    class _R:
                        def scalar_one_or_none(self_inner):
                            return raw
                    return _R()
            return _Session()

        assert await svc._getFewShotSimilarityMin(_sessionReturning("0.9")) == 0.9
        assert await svc._getFewShotSimilarityMin(_sessionReturning("0.0")) == 0.0
        assert await svc._getFewShotSimilarityMin(_sessionReturning("not-a-float")) == 0.6
        assert await svc._getFewShotSimilarityMin(_sessionReturning(None)) == 0.6

    @pytest.mark.asyncio
    async def test_fallback_on_no_hits(self) -> None:
        """检索无命中回退全量：mode=fallback。"""
        classes = self._classes(1, 2)
        service = self._service(classes)
        result, recall = await service._selectRelevantClasses(
            _FakeSession(), "供货量", classes
        )
        assert len(result) == 2
        assert recall.mode == "fallback"
        assert recall.classCount == 2

    @pytest.mark.asyncio
    async def test_response_carries_class_recall(self) -> None:
        """非流式 ChatResponse 附带 classRecall（pipeline 上下文透传）。"""
        service, _, _, _ = _buildService()
        response = await service.processMessage(
            _dto("各供应商的收货数量汇总"), _FakeSession()
        )
        assert response.intent == IntentType.QUERY.value
        # 默认 fake 无召回命中 → 回退全量，诊断仍需透出
        assert response.classRecall is not None
        assert response.classRecall.mode in ("fallback", "recall", "expanded")


class TestClassFilterHitSkipOds:
    """_selectRelevantClasses 召回入口 hits 过滤 ODS 业务表（2026-09-19 ODS_BPARTNER 事故）。

    现有 TestClassFilterExpansionSkipOds 只覆盖「扩边时跳过 ODS 邻居」——
    召回入口（Milvus 直接命中的 ODS_BPARTNER 等备份表）此前不过滤。
    LLM 拿到 ODS_BPARTNER 没有 SUPPLIER_CODE 等列就会幻觉属性名。
    """

    def _cls(self, cid: int, src: str) -> OntologyClass:
        return OntologyClass(
            id=cid, class_name=f"C{cid}", class_alias=None, description=None,
            source_table=src, properties=[],
        )

    def _service(self, classes, *, hits, joins=None):
        if joins is None:
            joins = []
        ontology = _FakeOntologyService(
            classes, searchHits=[SimpleNamespace(id=i) for i in hits], joins=joins
        )
        return _buildService(ontology=ontology)[0]

    @pytest.mark.asyncio
    async def test_ods_hit_filtered_out_at_recall(self) -> None:
        """hits 含 ODS_BPARTNER(2 ODS) + DWD_GOODS_RECEIPT_LINE(4 DWD)：
        ODS_BPARTNER 在 result 中必须不存在，DWD 类保留。
        """
        classes = [
            self._cls(2, "ODS_BPARTNER"),
            self._cls(4, "DWD_GOODS_RECEIPT_LINE"),
        ]
        service = self._service(classes, hits=[2, 4])
        result, _ = await service._selectRelevantClasses(
            _FakeSession(), "供货量", classes
        )
        ids = [c.id for c in result]
        assert 4 in ids
        assert 2 not in ids

    @pytest.mark.asyncio
    async def test_ods_dim_hit_kept(self) -> None:
        """ODS_DIM_* 是字典表（与 ODS_BPARTNER 这种业务备份表不同），保留。"""
        classes = [
            self._cls(2, "ODS_DIM_PAYMENT_TERM"),
            self._cls(4, "DWD_GOODS_RECEIPT_LINE"),
        ]
        service = self._service(classes, hits=[2, 4])
        result, _ = await service._selectRelevantClasses(
            _FakeSession(), "供货量", classes
        )
        ids = [c.id for c in result]
        assert 2 in ids
        assert 4 in ids

    @pytest.mark.asyncio
    async def test_all_ods_hits_filtered_returns_empty_relevant_fallback(self) -> None:
        """全部 hits 是 ODS：相关类应为空，按现有 no_match 路径回退全量（不误伤）。"""
        classes = [
            self._cls(2, "ODS_BPARTNER"),
            self._cls(3, "ODS_BPSUPPLIER"),
        ]
        service = self._service(classes, hits=[2, 3])
        result, recall = await service._selectRelevantClasses(
            _FakeSession(), "供货量", classes
        )
        # 全部被过滤 → relevant 为空 → 走 no_match 回退全量，不报错
        assert recall.mode == "fallback"
        assert recall.hitCount == 0
        assert {c.id for c in result} == {2, 3}


class TestClassRecallFallbackAppliesPruning:
    """H5：召回不可用时的降级必须与召回剪枝同口径（ODS 过滤 + max 截断）。

    此前降级是 `return list(allClasses)` 裸回退：Milvus/embedding 一挂，
    2026-09-19 ODS_BPARTNER 事故（LLM 在没有业务列的贴源备份表上幻觉属性名）
    连同「表越多越选错」原样回来 —— 降级路径不是免检路径。
    """

    def _cls(self, cid: int, src: str) -> OntologyClass:
        return OntologyClass(
            id=cid, class_name=f"C{cid}", class_alias=None, description=None,
            source_table=src, properties=[],
        )

    def _service(self, classes, *, boom=False, hits=None, joins=None):
        if boom:
            class _BoomSearchOntology(_FakeOntologyService):
                async def searchByKeyword(
                    self, query, *, topK=5, typeFilter=None, classOntologyIds=None
                ) -> list:
                    raise RuntimeError("Milvus 不可用")

            ontology = _BoomSearchOntology(classes)
        else:
            ontology = _FakeOntologyService(
                classes,
                searchHits=[SimpleNamespace(id=i) for i in (hits or [])],
                joins=joins or [],
            )
        return _buildService(ontology=ontology)[0]

    @pytest.mark.asyncio
    async def test_search_error_fallback_filters_ods_business_tables(self) -> None:
        """检索抛错降级：ODS 业务表仍须被过滤（旧实现原样放回全量）。"""
        classes = [self._cls(2, "ODS_BPARTNER"), self._cls(4, "DWD_GOODS_RECEIPT_LINE")]
        service = self._service(classes, boom=True)
        result, recall = await service._selectRelevantClasses(
            _FakeSession(), "供货量", classes
        )
        ids = {c.id for c in result}
        assert 4 in ids
        assert 2 not in ids
        assert recall.mode == "fallback"
        assert recall.classCount == 1

    @pytest.mark.asyncio
    async def test_no_hits_fallback_filters_ods_business_tables(self) -> None:
        """检索无命中降级：同样过滤 ODS 业务表（另一处回退分支）。"""
        classes = [self._cls(2, "ODS_BPARTNER"), self._cls(4, "DWD_GOODS_RECEIPT_LINE")]
        service = self._service(classes)
        result, recall = await service._selectRelevantClasses(
            _FakeSession(), "供货量", classes
        )
        assert {c.id for c in result} == {4}
        assert recall.mode == "fallback"

    @pytest.mark.asyncio
    async def test_no_match_fallback_filters_ods_business_tables(self) -> None:
        """命中解析不到任何类（no_match）降级：同样过滤 ODS 业务表。"""
        classes = [self._cls(2, "ODS_BPARTNER"), self._cls(4, "DWD_GOODS_RECEIPT_LINE")]
        service = self._service(classes, hits=[999])
        result, recall = await service._selectRelevantClasses(
            _FakeSession(), "供货量", classes
        )
        assert {c.id for c in result} == {4}
        assert recall.mode == "fallback"

    @pytest.mark.asyncio
    async def test_explicit_ods_request_keeps_ods_table_in_fallback(self) -> None:
        """显式点名 ODS 表（问题里带表名）：降级也不过过滤，与正常召回同口径。"""
        classes = [self._cls(2, "ODS_BPARTNER"), self._cls(4, "DWD_GOODS_RECEIPT_LINE")]
        service = self._service(classes, boom=True)
        result, _ = await service._selectRelevantClasses(
            _FakeSession(), "ODS_BPARTNER 里有哪些供应商", classes
        )
        assert {c.id for c in result} == {2, 4}

    @pytest.mark.asyncio
    async def test_fallback_ranks_by_layer_before_truncation(self) -> None:
        """降级也要截到 CLASS_FILTER_MAX_CLASSES，且截断按层优先而非取输入前缀。"""
        import app.services.chat_service as chat_module

        cap = chat_module._CLASS_FILTER_MAX_CLASSES_DEFAULT
        classes = [
            self._cls(100 + i, f"UNKNOWN_T{i}") for i in range(cap + 5)
        ] + [
            self._cls(1, "ADS_ORDER_SUMMARY"),
            self._cls(2, "DWD_GOODS_RECEIPT_LINE"),
        ]
        service = self._service(classes, boom=True)
        result, recall = await service._selectRelevantClasses(
            _FakeSession(), "供货量", classes
        )
        assert len(result) == cap
        assert recall.classCount == cap
        assert recall.truncated is True
        # 高优先层（ADS/DWD）在输入尾部，仍须进保留集 —— 证明截断前有层排序
        assert {1, 2} <= {c.id for c in result}

    @pytest.mark.asyncio
    async def test_fallback_is_not_truncated_when_under_cap(self) -> None:
        """未触顶时 truncated=False（诊断不能误报截断）。"""
        classes = [self._cls(4, "DWD_GOODS_RECEIPT_LINE")]
        service = self._service(classes, boom=True)
        result, recall = await service._selectRelevantClasses(
            _FakeSession(), "供货量", classes
        )
        assert [c.id for c in result] == [4]
        assert recall.truncated is False

    @pytest.mark.asyncio
    async def test_ods_only_hits_branch_falls_back_filtered(self) -> None:
        """命中全为 ODS 但库里还有非 ODS 类：降级给非 ODS 子集，而不是全量。"""
        classes = [
            self._cls(2, "ODS_BPARTNER"),
            self._cls(3, "ODS_BPSUPPLIER"),
            self._cls(5, "DWD_GOODS_RECEIPT_LINE"),
        ]
        service = self._service(classes, hits=[2, 3])
        result, recall = await service._selectRelevantClasses(
            _FakeSession(), "供货量", classes
        )
        assert {c.id for c in result} == {5}
        assert recall.mode == "fallback"

    @pytest.mark.asyncio
    async def test_fallback_logs_reason_and_pruning(self, caplog) -> None:
        """降级日志同时给出「为什么降级」与「降级后做了什么」（过滤/截断）供聚合。"""
        classes = [self._cls(2, "ODS_BPARTNER"), self._cls(4, "DWD_GOODS_RECEIPT_LINE")]
        service = self._service(classes, boom=True)
        with caplog.at_level(logging.WARNING):
            await service._selectRelevantClasses(_FakeSession(), "供货量", classes)
        assert "reason=search_error" in caplog.text  # 既有口径不变（回退率聚合用）
        assert "本体类回退降级" in caplog.text
        assert "odsFiltered=1" in caplog.text
        # 回退率按行聚合：每个降级事件只能有一行带 reason=（否则倍率翻倍）
        assert caplog.text.count("reason=search_error") == 1

    @pytest.mark.asyncio
    async def test_all_ods_ontology_keeps_list_instead_of_empty(self, caplog) -> None:
        """退化场景（全库只有 ODS 业务表）：宁可保留原样，也不能给出空 schema。"""
        classes = [self._cls(2, "ODS_BPARTNER"), self._cls(3, "ODS_BPSUPPLIER")]
        service = self._service(classes, boom=True)
        with caplog.at_level(logging.WARNING):
            result, recall = await service._selectRelevantClasses(
                _FakeSession(), "供货量", classes
            )
        assert {c.id for c in result} == {2, 3}
        assert recall.mode == "fallback"
        # 退化分支自己也带 reason= 的话，该场景的回退率会被算成 2 倍（见 1-1 聚合口径）
        assert caplog.text.count("reason=search_error") == 1


def _mk_class(*, id, source_table):
    """构造测试用 OntologyClass（绕开 SQLAlchemy 初始化，仅用于纯函数单测）。"""
    from app.domain.models import OntologyClass

    return OntologyClass(
        id=id,
        class_name=f"cls_{id}",
        class_alias=None,
        description=None,
        source_table=source_table,
        properties=[],
    )


class TestClassLayerSelection:
    """feat-layer-priority: 层优先排序 + ODS 显式请求 + DIM 维度词触发。"""

    def test_ads_layer_ranked_first(self) -> None:
        cls_ads = _mk_class(id=80, source_table="ADS_X")
        cls_dws = _mk_class(id=70, source_table="DWS_Y")
        cls_dwd = _mk_class(id=60, source_table="DWD_Z")
        cls_dim = _mk_class(id=50, source_table="DIM_W")
        cls_ods_business = _mk_class(id=40, source_table="ODS_V")
        classes = [cls_ods_business, cls_dwd, cls_dim, cls_dws, cls_ads]

        ranked = sorted(classes, key=lambda c: _LAYER_RANK[_getClassLayer(c)])

        assert [_getClassLayer(c) for c in ranked] == [
            "ADS",
            "DWS",
            "DWD",
            "DIM",
            "ODS_BUSINESS",
        ]

    def test_ods_excluded_by_default(self) -> None:
        # question="B019 供应商编号" — 非显式 ODS
        question = "B019 供应商编号"
        explicit = _isExplicitOdsRequest(question)
        assert explicit is False
        assert _isDimensionHint(question) is True  # "编号" 触发 DIM 关联

    def test_ods_included_when_explicit_request(self) -> None:
        question = "ODS_BPARTNER 里有什么供应商"
        assert _isExplicitOdsRequest(question) is True
        assert _isDimensionHint(question) is False

    def test_dimension_hint_trigger_keywords(self) -> None:
        for q in ("物料描述是什么", "供应商名称", "物料编码", "维度信息"):
            assert _isDimensionHint(q) is True, q

    def test_ods_dict_kept_by_default(self) -> None:
        # ODS_DIM_* 是字典表，应保留
        cls = _mk_class(id=99, source_table="ODS_DIM_SUPPLIER")
        assert _getClassLayer(cls) == "ODS_DICT"


class TestStatePlanObservability:
    """M3：历史查询计划（DB JSONB）解析降级必须可观测，但**不收紧口径**。

    历史 JSONB 可能来自旧版本或被直写破坏；收紧会让历史会话整段失败，
    故只记 reason= 日志，并保持「返回计划（而非 None）」的既有语义——
    REFINE 直写闸门看 `plan is None` 判成败，误判会把成功的重写判死。
    """

    @staticmethod
    def _state(lastPlan: dict | None) -> SessionQueryState:
        return SessionQueryState(
            session_id="s1",
            last_question="上一轮问题",
            last_plan=lastPlan,
            last_sql="SELECT 1",
        )

    def test_corrupt_history_plan_renders_and_logs_single_reason(self, caplog) -> None:
        service, _, _, _ = _buildService()
        state = self._state({"target": "查询", "joins": "A=B"})
        with caplog.at_level(logging.WARNING, logger="app.services.chat_service"):
            prompt = service._buildStatePrompt(state, IntentType.REFINE, _STATE_HISTORY_FIELD_LIMIT_DEFAULT)
        assert "上一轮查询计划" in prompt
        reasonLines = [r for r in caplog.records if "reason=" in r.getMessage()]
        assert len(reasonLines) == 1
        assert "reason=PLAN_HISTORY_DEGRADED" in reasonLines[0].getMessage()
        assert "joins:PLAN_FIELD_NOT_A_LIST(str)" in reasonLines[0].getMessage()

    def test_corrupt_history_plan_is_not_treated_as_none(self) -> None:
        service, _, _, _ = _buildService()
        plan = _statePlan(self._state({"target": "查询", "joins": "A=B"}))
        assert plan is not None
        assert plan.target == "查询"

    def test_clean_history_plan_logs_nothing(self, caplog) -> None:
        service, _, _, _ = _buildService()
        with caplog.at_level(logging.WARNING, logger="app.services.chat_service"):
            service._buildStatePrompt(
                self._state({"target": "查询"}), IntentType.REFINE, _STATE_HISTORY_FIELD_LIMIT_DEFAULT
            )
        assert "reason=" not in caplog.text

    def test_absent_last_plan_returns_none_without_logging(self, caplog) -> None:
        with caplog.at_level(logging.WARNING, logger="app.services.chat_service"):
            assert _statePlan(self._state(None)) is None
        assert "reason=" not in caplog.text


class TestDatasourceTypeFailFast:
    """数据源类型脏值在流水线边界拒绝（2026-10-02，fail fast）。

    data_source.type 走 API 创建时由枚举 DTO 挡住（422），但手工改库/seed
    仍可能写入脏值。此前 resolveDialect 会静默回退 Oracle —— 给 MySQL 库
    生成 ROWNUM 语法执行必错。现在 _buildPipelineContext 在任何 LLM 消费
    **之前**用 coerceDatasourceType 严格校验。

    注：正向链路（合法 type 正常出 SQL）由既有 full-pipeline 测试覆盖
    （当前该文件部分用例因陈旧夹具红，与本守卫无关，见 changes 记录）。
    """

    async def test_unknown_type_fails_fast_before_llm(self) -> None:
        ds = _datasource()
        ds.type = "bogusdb"
        service, llm, _, adapter = _buildService(datasource=ds)
        with pytest.raises(ValidationError) as excInfo:
            await service.processMessage(_dto("各供应商的收货数量汇总"), _FakeSession())
        msg = str(excInfo.value.message)
        assert "ZJTH" in msg          # 数据源名（可定位是哪个库）
        assert "bogusdb" in msg       # 脏值原文
        assert "重新保存" in msg       # 可操作指引
        # fail fast 的实质：一分钱 LLM 都没花，一步 SQL 都没执行
        assert llm.calls == []
        assert adapter.executedSql is None
