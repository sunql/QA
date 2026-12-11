"""v3.1 A7 集成守卫：classifyAndRecall needRecall=True 路径 + 单步 QUERY LLM 基线。

真实 PostgreSQL（独立容器 qa-pg-a1 / host 5434）+ 完整 ChatService 链路。
复用 test_chat_service_state.py 同款 _PipelineLlm / 假依赖模式（不重复造）；
focus 在通道 1 入口的集成语义：

1. needRecall=True 走真实本体类召回（fake ontology 注入 searchHits，验证
   classes/recallInfo 正常产出且 LLM 不被触达）；
2. 单步 QUERY 链路（plan + SQL 生成）LLM 调用 == 2，且 classify/recall 路径
   LLM 调用 == 0（既有 test_chat_service_state.py 与 test_chat_service.py 已
   覆盖 len(llm.calls)==4 的全量断言；本测试聚焦 plan+SQL 的零漂移基线）。
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from app.domain.enums import ChartType, DataSourceType, IntentType
from app.domain.exceptions import DataSourceInactiveError, NotFoundError
from app.domain.models import DataSource, LlmConfig, OntologyClass, SessionQueryState
from app.domain.schemas import ChatRequest
from app.services.chat_service import ChatService
from app.services.intent_service import IntentService


class _Resp:
    def __init__(self, content: str) -> None:
        self.content = content
        self.modelName = "test-model"
        self.promptTokens = 10
        self.completionTokens = 5


class _PipelineLlm:
    """按 prompt 内容路由回复：plan JSON / SQL / chart JSON / answer。"""

    def __init__(self) -> None:
        self.calls: list[list[tuple[str, str]]] = []

    async def complete(self, messages, **kwargs) -> _Resp:  # noqa: ANN001, ANN202
        self.calls.append([(m.role, m.content) for m in messages])
        system = messages[0].content
        user = messages[1].content
        if "图表类型" in user:
            return _Resp('{"title":{"text":"t"},"series":[{"type":"bar","data":[1,2]}]}')
        if "解析为查询计划" in system:
            # selectedClasses 必须与召回到的 OntologyClass.class_name 一致，
            # 否则 plan 校验因引用不可解析而判 PLAN_EMPTY
            return _Resp(
                '{"target":"各供应商的收货数量汇总","selectedClasses":["PRECEIPT"]}'
            )
        if "生成 SQL 时必须" in system:
            return _Resp(
                "```sql\nSELECT NAME, SUM(QTY) AS TOTAL_QTY FROM ZJTH.PRECEIPT "
                "GROUP BY NAME FETCH FIRST 10 ROWS ONLY\n```"
            )
        return _Resp("查询完成，共 2 条记录。")


class _FakeDatasource:
    def __init__(self, ds: DataSource) -> None:
        self._ds = ds

    async def get(self, session, datasourceId: int) -> DataSource:  # noqa: ANN001
        if datasourceId != self._ds.id:
            raise NotFoundError(f"数据源 {datasourceId} 不存在")
        return self._ds


class _FakeOntology:
    """注入召回命中——验证 classifyAndRecall needRecall=True 真实召回路径。"""

    def __init__(self, hits: list, allClasses: list[OntologyClass]) -> None:
        self._hits = hits
        self._classes = allClasses
        # 记录收到的本体类 id 作用域（Gap A：作用域只收窄向量检索窗口）
        self._scopeCalls: list[list[int] | None] = []

    async def listClasses(self, session) -> list[OntologyClass]:  # noqa: ANN001
        return self._classes

    async def searchByKeyword(  # noqa: ANN001
        self, query, *, topK=5, typeFilter=None, classOntologyIds=None
    ) -> list:
        self._scopeCalls.append(classOntologyIds)
        return self._hits

    async def listJoins(self, session) -> list:  # noqa: ANN001
        return []


class _FakeAdapter:
    def __init__(self, rows: list[dict]) -> None:
        self._rows = rows

    async def execute_read_only(self, sql: str) -> list[dict]:  # noqa: ANN001
        return self._rows


class _FakeRouter:
    def __init__(self, config: LlmConfig) -> None:
        self._config = config

    def selectModel(self, configs, prompt, ctx) -> LlmConfig:  # noqa: ANN001
        return self._config

    def selectFallbackModel(self, configs, excludeId):  # noqa: ANN001
        return None


class _FakeTokenUsage:
    async def getSessionCost(self, session, sessionId):  # noqa: ANN001
        return Decimal("0")

    async def getSessionTurnCount(self, session, sessionId):  # noqa: ANN001
        return 0

    async def getLastModelId(self, session, sessionId):  # noqa: ANN001
        return None

    async def recordUsage(self, session, **kwargs) -> None:  # noqa: ANN001
        pass


def _config() -> LlmConfig:
    return LlmConfig(
        id=1, model_name="test-model", provider="openai",
        cost_per_1k_input=Decimal("0.001"), cost_per_1k_output=Decimal("0.002"),
    )


def _datasource() -> DataSource:
    return DataSource(
        id=1, name="ZJTH", type=DataSourceType.ORACLE,
        host="h", port=1521, database_name="svc",
        username="u", password_encrypted="cipher",
    )


# 会话状态的三元 scope（userId, datasourceId, sessionId）里的 userId。
# 写侧无 userId ⇒ is_stub=True ⇒ 读侧排除 ⇒ 上一轮状态读不回来（见
# test_reclassify_with_prior_state 的注释）。
_TEST_USER_ID = 7


def _dto(question: str) -> ChatRequest:
    return ChatRequest(sessionId="a7-session", question=question, datasourceId=1)


def _buildService(*, llm: _PipelineLlm, ontology: _FakeOntology) -> ChatService:
    return ChatService(
        intentService=IntentService(),
        datasourceService=_FakeDatasource(_datasource()),
        ontologyService=ontology,  # type: ignore[arg-type]
        modelRouterService=_FakeRouter(_config()),  # type: ignore[arg-type]
        tokenUsageService=_FakeTokenUsage(),  # type: ignore[arg-type]
        llmFactory=lambda c: llm,
        adapterProvider=lambda did, ds: _FakeAdapter(  # noqa: ANN202
            [{"NAME": "A", "QTY": Decimal(10)}, {"NAME": "B", "QTY": Decimal(20)}]
        ),
    )


class _FakeHit:
    def __init__(self, clsId: int, score: float = 0.9) -> None:
        self.id = clsId
        self.score = score


def _class(clsId: int, table: str) -> OntologyClass:
    return OntologyClass(
        id=clsId, class_name="PRECEIPT",
        source_table=table, valid_from=None, valid_to=None,
    )


class TestClassifyAndRecallIntegration:
    async def test_need_recall_path_returns_classes_and_recall_info(
        self, dbSession,
    ) -> None:
        """needRecall=True + QUERY 意图：召回真实跑通，LLM 工厂零调用。"""
        classes = [
            _class(1, "DWD_PRECEIPT"),
            _class(2, "DWD_PRECEIPT_DETAIL"),
        ]
        hits = [_FakeHit(1, 0.95), _FakeHit(2, 0.8)]
        llm = _PipelineLlm()
        service = _buildService(
            llm=llm,
            ontology=_FakeOntology(hits=hits, allClasses=classes),
        )

        classified = await service.classifyAndRecall(
            dbSession, "各供应商的收货数量汇总",
            sessionId="a7-recall-test", needRecall=True,
        )

        assert classified.intentResult.intent is IntentType.QUERY
        assert classified.intentResult.semanticState is not None
        # 召回产物来自真实 _selectRelevantClasses（mode="recall"，未扩边）
        assert classified.recallInfo is not None
        assert classified.recallInfo.hitCount == 2
        assert {c.id for c in classified.classes} == {1, 2}
        # 无状态记录 → state=None
        assert classified.state is None
        # 通道 1 召回路径零 LLM 调用
        assert llm.calls == []

    async def test_non_recall_intent_with_need_recall_skips_recall(
        self, dbSession,
    ) -> None:
        """CHITCHAT 等不进 NL2SQL 的意图：needRecall=True 也跳过召回（省检索）。"""
        llm = _PipelineLlm()
        service = _buildService(
            llm=llm,
            ontology=_FakeOntology(hits=[], allClasses=[]),
        )
        classified = await service.classifyAndRecall(
            dbSession, "你好", sessionId="a7-chitchat", needRecall=True,
        )
        assert classified.intentResult.intent is IntentType.CHITCHAT
        assert classified.classes == []
        assert classified.recallInfo is None
        assert llm.calls == []

    async def test_reclassify_with_prior_state(self, dbSession) -> None:
        """有会话状态时重分类为 REFINE（会话状态经真实 PG）。"""
        await service_saveState(dbSession)
        llm = _PipelineLlm()
        service = _buildService(
            llm=llm,
            ontology=_FakeOntology(hits=[], allClasses=[]),
        )
        classified = await service.classifyAndRecall(
            dbSession, "按数量降序排序",
            sessionId="a7-prior", needRecall=False,
            userId=_TEST_USER_ID,
        )
        assert classified.intentResult.intent is IntentType.REFINE
        assert classified.state is not None
        assert classified.state.last_question == "各供应商的收货数量汇总"
        assert llm.calls == []


async def service_saveState(session) -> None:
    """为重分类测试准备 SessionQueryState（真实 PG upsert）。"""
    service = ChatService()
    await service._saveQueryState(  # type: ignore[attr-defined]
        session,
        "a7-prior",
        question="各供应商的收货数量汇总",
        plan=None, sql=None, resultColumns=[],
        # ⚠️ 必须带 userId：`_saveQueryState` 在 userId 为空时写 is_stub=True，
        # 而 `_loadQueryState` 无条件排除 stub 行 ⇒ 读回 None ⇒ 重分类退化成
        # 普通 QUERY，本用例的 REFINE 断言永远不成立（S4 根因，
        # 与 test_chat_follow_up_cascade 同源）。
        userId=_TEST_USER_ID,
    )
    # 验证建好（防止无 DB 时悬空）
    from sqlalchemy import select
    row = (await session.execute(
        select(SessionQueryState).where(SessionQueryState.session_id == "a7-prior")
    )).scalar_one()
    assert row.last_question == "各供应商的收货数量汇总"


class TestSingleStepQueryLlmBaseline:
    """单步 QUERY 链路的 LLM 调用基线（plan + SQL == 2；classify/recall == 0）。

    既有 unit/test_chat_service.py:test_full_pipeline_returns_complete_response 已
    覆盖 ``len(llm.calls)==4`` 与 plan/SQL 位置断言。本测试在真实 PG 下重复一遍，
    并显式以 system prompt 标记筛 plan/SQL 调用次数，验证 A7 收口未漂移。
    """

    async def test_single_step_query_makes_two_llm_calls_plan_and_sql(
        self, dbSession,
    ) -> None:
        """验收：单步 QUERY 链路 plan + SQL 生成共 2 次 LLM 调用，classify/recall 路径 0 次。"""
        llm = _PipelineLlm()
        # 注入一个本体类 → plan 阶段能产出 selected_classes → 链路跑通
        classes = [_class(1, "DWD_PRECEIPT")]
        hits = [_FakeHit(1, 0.95)]
        service = _buildService(
            llm=llm,
            ontology=_FakeOntology(hits=hits, allClasses=classes),
        )
        await service.processMessage(_dto("各供应商的收货数量汇总"), dbSession)

        # 按 system prompt 标记筛选计划/SQL 两阶段调用
        planCalls = [
            c for c in llm.calls if "解析为查询计划" in c[0][0][1]
        ]
        sqlCalls = [
            c for c in llm.calls if "生成 SQL 时必须" in c[0][0][1]
        ]
        assert llm.calls, "LLM 完全未被调用——前置拦截（L1/L4/分类）可能异常"
        # 按 system prompt 标记筛选计划/SQL 两阶段调用（c[0][1]=content of first message）
        planCalls = [
            c for c in llm.calls if "解析为查询计划" in c[0][1]
        ]
        sqlCalls = [
            c for c in llm.calls if "生成 SQL 时必须" in c[0][1]
        ]
        assert len(planCalls) == 1, f"计划阶段调用次数={len(planCalls)}，期望 1"
        assert len(sqlCalls) == 1, f"SQL 阶段调用次数={len(sqlCalls)}，期望 1"
        # 完整流水线（参考既有 unit/test_chat_service.py:test_full_pipeline_returns_complete_response
        # 的 len(llm.calls)==4）保持 4 次总调用。
        assert len(llm.calls) == 4, f"单步 QUERY 流水线总调用={len(llm.calls)}，期望 4"


# ---------------------------------------------------------------------------
# 2026-11-19 数据源过滤（Harness/changes/2026-11-19-recall-datasource-filter-anchor）：
# 跨源幽灵类不得进候选集；三态披露合并进 recallInfo。
# ---------------------------------------------------------------------------
from types import SimpleNamespace  # noqa: E402

from app.domain.models import SchemaCache  # noqa: E402
from app.services.recall_datasource_filter import (  # noqa: E402, F401（下批接线用）
    applyDatasourceRecallFilter,
)


def _recallService(ontology: _FakeOntology) -> ChatService:
    """三用例共用：构造走 classifyAndRecall 通道 1 的 ChatService（LLM 零调用）。"""
    return _buildService(llm=_PipelineLlm(), ontology=ontology)


def _hit(cls: OntologyClass) -> SimpleNamespace:
    return SimpleNamespace(id=cls.id, score=0.9)


@pytest.mark.asyncio
async def test_recall_filters_cross_source_class_and_discloses(dbSession) -> None:
    # Arrange：schema_cache 只登记 DIM_SUPPLIER；本体里另有跨源幽灵类
    ds = _datasource()
    ds.id = 7
    ds.name = "THBI"
    dbSession.add(ds)
    dbSession.add(SchemaCache(
        datasource_id=7, schema_name="THBI",
        schema_data=[{"table_name": "DIM_SUPPLIER", "owner": "THBI", "columns": []}],
        schema_version="t1",
    ))
    await dbSession.flush()
    ghost = OntologyClass(
        class_name="MAIN_DATA_SUPPLIER", source_table="main_data_supplier")
    real = OntologyClass(
        class_name="DIM_SUPPLIER", class_alias="供应商主数据", source_table="DIM_SUPPLIER")
    for c in (ghost, real):
        dbSession.add(c)
    await dbSession.flush()
    fakeOntology = _FakeOntology(hits=[_hit(real)], allClasses=[ghost, real])
    service = _recallService(fakeOntology)

    # Act
    result = await service.classifyAndRecall(
        dbSession, "公司目前有多少供应商", sessionId=None,
        needRecall=True, datasourceId=7,
    )

    # Assert：幽灵类被滤、真类保留、披露计数正确（执行态：skipped=None + filtered=N）
    assert [c.class_name for c in result.classes] == ["DIM_SUPPLIER"]
    assert result.recallInfo.datasourceFiltered == 1
    assert result.recallInfo.datasourceFilterSkipped is None


@pytest.mark.asyncio
async def test_recall_fail_open_when_schema_cache_missing(dbSession) -> None:
    # Arrange：datasourceId 有值但无任何 schema_cache 行 ⇒ fail-open 不过滤
    ds = _datasource()
    ds.id = 9
    ds.name = "NO_CACHE"
    dbSession.add(ds)
    await dbSession.flush()
    ghost = OntologyClass(
        class_name="MAIN_DATA_SUPPLIER", source_table="main_data_supplier")
    fakeOntology = _FakeOntology(hits=[], allClasses=[ghost])
    service = _recallService(fakeOntology)

    result = await service.classifyAndRecall(
        dbSession, "公司目前有多少供应商", sessionId=None,
        needRecall=True, datasourceId=9,
    )

    assert [c.class_name for c in result.classes] == ["MAIN_DATA_SUPPLIER"]
    assert result.recallInfo.datasourceFiltered == 0
    assert result.recallInfo.datasourceFilterSkipped == "no_cache"


@pytest.mark.asyncio
async def test_recall_skips_filter_without_datasource(dbSession) -> None:
    ghost = OntologyClass(
        class_name="MAIN_DATA_SUPPLIER", source_table="main_data_supplier")
    fakeOntology = _FakeOntology(hits=[], allClasses=[ghost])
    service = _recallService(fakeOntology)

    result = await service.classifyAndRecall(
        dbSession, "公司目前有多少供应商", sessionId=None, needRecall=True,
    )

    assert [c.class_name for c in result.classes] == ["MAIN_DATA_SUPPLIER"]
    assert result.recallInfo.datasourceFilterSkipped == "no_datasource"


@pytest.mark.asyncio
async def test_single_step_query_schema_excludes_cross_source_class(dbSession) -> None:
    # Arrange：单步 QUERY 链（plan/schema 第二调用点）——schema_cache 只登记
    # PRECEIPT 真表；本体另有跨源幽灵类 MAIN_DATA_SUPPLIER，不得进 plan prompt。
    dbSession.add(_datasource())
    dbSession.add(SchemaCache(
        datasource_id=1, schema_name="ZJTH",
        schema_data=[{"table_name": "PRECEIPT", "owner": "ZJTH", "columns": []}],
        schema_version="t1",
    ))
    await dbSession.flush()
    # _fallbackRecall 会丢弃 id=None 的类 ⇒ 必须给 id。用瞬态对象 + 显式大 id
    # （测试库有本体种子，小 id 撞 pkey；瞬态避免落库后 buildSchemaText 同步
    # 访问 cls.properties 触发 MissingGreenlet）。
    real = _class(900001, "PRECEIPT")
    ghost = OntologyClass(
        id=900002, class_name="MAIN_DATA_SUPPLIER",
        source_table="main_data_supplier")
    llm = _PipelineLlm()
    # hits=[] 触发 _fallbackRecall：候选池全量保留进 plan/schema（生产事故路径）。
    # 若 hits=[real]，检索阶段已把幽灵类裁掉，第二调用点泄漏被假绿掩盖。
    service = _buildService(
        llm=llm,
        ontology=_FakeOntology(hits=[], allClasses=[ghost, real]),
    )

    # Act：同一 service.run/saveState 入口发起单步 QUERY
    await service.processMessage(_dto("公司目前有多少供应商"), dbSession)

    # Assert：plan 阶段 LLM 收到的 schema 文本不含幽灵表、含真表。
    # 注意：类清单经 buildSchemaText 注入 plan 调用的 **system prompt**
    # （schemaPart），不在 user 消息里——断言覆盖整条 plan 调用的全部消息。
    planCalls = [c for c in llm.calls if "解析为查询计划" in c[0][1]]
    assert len(planCalls) == 1, f"计划阶段调用次数={len(planCalls)}，期望 1"
    planText = "\n".join(content for _, content in planCalls[0])
    assert "MAIN_DATA_SUPPLIER" not in planText.upper()
    assert "PRECEIPT" in planText.upper()


# ---------------------------------------------------------------------------
# 2026-11-19 关键词锚定（Task 6）：向量漏选的类经问句片段字面匹配强制纳入候选，
# 排在向量命中之前（MAX_CLASSES 截断保锚）；anchoredCount 只计「新增」锚定。
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_anchor_forces_missed_class_into_candidates(dbSession) -> None:
    # Arrange：向量只命中 SUPPLY_ACCESS，DIM_SUPPLIER 漏选；问句含「供应商」
    # ⇒ 两个类的别名都包含该片段，但 DIM_SUPPLIER 未在向量命中里 ⇒ 必须被
    # 锚定强制纳入且排在命中之前。落库 flush 拿真实 id（锚定跳过 id=None，
    # 命中解析同样靠 id——brief 原型的瞬态对象走不到正常命中路径）。
    real = OntologyClass(
        class_name="DIM_SUPPLIER", class_alias="供应商主数据",
        source_table="DIM_SUPPLIER")
    other = OntologyClass(
        class_name="SUPPLY_ACCESS", class_alias="供应商准入",
        source_table="SUPPLY_ACCESS")
    for c in (real, other):
        dbSession.add(c)
    await dbSession.flush()
    fakeOntology = _FakeOntology(hits=[_hit(other)], allClasses=[real, other])
    service = _recallService(fakeOntology)

    result = await service.classifyAndRecall(
        dbSession, "公司目前有多少供应商", sessionId=None, needRecall=True,
    )

    names = [c.class_name for c in result.classes]
    assert "DIM_SUPPLIER" in names  # 漏选类被锚定捞回
    assert names.index("DIM_SUPPLIER") < names.index("SUPPLY_ACCESS")  # 锚定在前
    assert result.recallInfo.anchoredCount == 1  # 只计「向量没捞到、靠锚定新增」


@pytest.mark.asyncio
async def test_cross_source_class_is_not_anchored(dbSession) -> None:
    # Arrange：跨源幽灵类的**别名同样匹配问句**（「供应商」）⇒ 若跨源过滤失效，
    # 锚定会把它捞回候选并置顶，比向量路径更确定性地复现生产事故
    # （main_data_supplier → ORA-00942）。schema_cache 只登记本源的 SUPPLY_ACCESS。
    ds = _datasource()
    ds.id = 880001
    ds.name = "GHOST_SRC"
    dbSession.add(ds)
    dbSession.add(SchemaCache(
        datasource_id=880001, schema_name="GHOST_SRC",
        schema_data=[{"table_name": "SUPPLY_ACCESS", "owner": "GHOST_SRC", "columns": []}],
        schema_version="t1",
    ))
    await dbSession.flush()
    ghost = OntologyClass(
        class_name="MAIN_DATA_SUPPLIER", class_alias="供应商主数据",
        source_table="main_data_supplier")
    real = OntologyClass(
        class_name="SUPPLY_ACCESS", class_alias="供应商准入",
        source_table="SUPPLY_ACCESS")
    for c in (ghost, real):
        dbSession.add(c)
    await dbSession.flush()
    fakeOntology = _FakeOntology(hits=[_hit(real)], allClasses=[ghost, real])
    service = _recallService(fakeOntology)

    result = await service.classifyAndRecall(
        dbSession, "公司目前有多少供应商", sessionId=None,
        needRecall=True, datasourceId=880001,
    )

    names = [c.class_name for c in result.classes]
    assert "MAIN_DATA_SUPPLIER" not in names  # 跨源幽灵类既不命中也不被锚定
    assert result.recallInfo.datasourceFiltered == 1
    assert result.recallInfo.anchoredCount == 0


@pytest.mark.asyncio
async def test_anchor_rescues_when_vector_hits_resolve_to_nothing(dbSession) -> None:
    """Gap B 集成守卫（已按数据源收窄口径）：向量命中解析不出本地类 ⇒ 锚定接管。

    生产实证路径（2026-11-19）：跨源过滤后 94 个本地类，向量 top20 全落在
    跨源/墓碑类上 ⇒ 0 命中解析 ⇒ `no_match` 早退 ⇒ 兜底把 43 个本地类全塞进
    schema（召回裁剪被架空）。锚定块原先位于早退之后 ⇒ 从未执行。

    本用例：**带数据源 + schema_cache**（候选集已按数据源收窄 ⇒ 救援闸门放行），
    跨源幽灵类 MAIN_DATA_SUPPLIER 的别名同样含「供应商」：
    - 向量命中一个**解析不出的类 id**（模拟跨源/墓碑类）⇒ 走 no_match 分支；
    - 问句「供应商」字面命中 DIM_SUPPLIER ⇒ 窗口应收敛到它一个；
    - 幽灵类不得进窗口（锚定跑在**过滤后**的候选集上）。
    """
    ds = _datasource()
    ds.id = 880002
    ds.name = "RESCUE_SRC"
    dbSession.add(ds)
    dbSession.add(SchemaCache(
        datasource_id=880002, schema_name="RESCUE_SRC",
        schema_data=[
            {"table_name": "DIM_SUPPLIER", "owner": "RESCUE_SRC", "columns": []},
            {"table_name": "RECEIPT", "owner": "RESCUE_SRC", "columns": []},
        ],
        schema_version="t1",
    ))
    await dbSession.flush()
    supplier = OntologyClass(
        class_name="DIM_SUPPLIER", class_alias="供应商主数据",
        source_table="DIM_SUPPLIER")
    receipt = OntologyClass(
        class_name="RECEIPT", class_alias="收货单", source_table="RECEIPT")
    ghost = OntologyClass(
        class_name="MAIN_DATA_SUPPLIER", class_alias="供应商主数据",
        source_table="main_data_supplier")
    for c in (supplier, receipt, ghost):
        dbSession.add(c)
    await dbSession.flush()
    ghostHit = SimpleNamespace(id=supplier.id + 1000000, score=0.9)
    fakeOntology = _FakeOntology(
        hits=[ghostHit], allClasses=[supplier, receipt, ghost])
    service = _recallService(fakeOntology)

    result = await service.classifyAndRecall(
        dbSession, "公司目前有多少供应商", sessionId=None,
        needRecall=True, datasourceId=880002,
    )

    names = [c.class_name for c in result.classes]
    assert names == ["DIM_SUPPLIER"]  # 收敛到锚定类（不是全量本地类宽窗）
    assert "MAIN_DATA_SUPPLIER" not in names  # 跨源幽灵类不因锚定回魂
    assert result.recallInfo.mode == "rescue"
    assert result.recallInfo.anchoredCount == 1
    assert result.recallInfo.datasourceFilterSkipped is None


@pytest.mark.asyncio
async def test_anchor_rescue_blocked_when_candidates_not_datasource_scoped(
    dbSession,
) -> None:
    """闸门 1 集成守卫：候选集未按数据源收窄（未选数据源）⇒ 救援不接管。

    未选数据源时锚定命中可能全是别源的类，窄窗一旦只含别源表就是必然的
    ORA-00942 ⇒ 保留原宽窗（mode=fallback），不做收窄。
    """
    supplier = OntologyClass(
        class_name="DIM_SUPPLIER", class_alias="供应商主数据",
        source_table="DIM_SUPPLIER")
    receipt = OntologyClass(
        class_name="RECEIPT", class_alias="收货单", source_table="RECEIPT")
    for c in (supplier, receipt):
        dbSession.add(c)
    await dbSession.flush()
    ghostHit = SimpleNamespace(id=supplier.id + 1000000, score=0.9)
    fakeOntology = _FakeOntology(hits=[ghostHit], allClasses=[supplier, receipt])
    service = _recallService(fakeOntology)

    result = await service.classifyAndRecall(
        dbSession, "公司目前有多少供应商", sessionId=None, needRecall=True,
    )

    assert result.recallInfo.datasourceFilterSkipped == "no_datasource"
    assert result.recallInfo.mode == "fallback"  # 未收窄 ⇒ 不接管
    assert result.recallInfo.anchoredCount == 0


@pytest.mark.asyncio
async def test_chat_recall_rejects_inactive_datasource(dbSession) -> None:
    """L2 纵深经召回入口（C 方案）：停用源显式传入 ⇒ DataSourceInactiveError（409）。

    ds2 形态：is_active=false 的源此前只被 UI 下拉挡住（B 方案），
    显式传 id 的 API 仍走得通 ⇒ 1119 跨源幽灵表复现入口。classifyAndRecall
    不经 _buildPipelineContext 的 get()，数据源直接进过滤层 ⇒ 本用例锁的是
    **过滤层 L2**：ds 行落库（session.get 命中）⇒ raise 先于 schema_cache 读取。
    反向守卫：删掉 recall_datasource_filter 的 ensureDatasourceActive ⇒ 本用例必失败。
    """
    ds = _datasource()
    ds.id = 880003
    ds.is_active = False
    dbSession.add(ds)
    await dbSession.flush()
    service = _recallService(_FakeOntology(hits=[], allClasses=[]))

    with pytest.raises(DataSourceInactiveError):
        await service.classifyAndRecall(
            dbSession, "公司目前有多少供应商", sessionId=None,
            needRecall=True, datasourceId=880003,
        )


@pytest.mark.asyncio
async def test_chat_pipeline_context_rejects_inactive_datasource(dbSession) -> None:
    """L1 入口守卫（C 方案）：QUERY 管线对停用源在任何 LLM 调用前拒绝（409）。

    _buildPipelineContext 经 ``self._datasource.get`` 拿源（生产=真实服务；
    本用例用 _FakeDatasource 直返停用源）⇒ ensureDatasourceActive 必须紧跟。
    多步链路的 pc.ds 取自同一 ctx ⇒ 本处一并覆盖。
    反向守卫：删掉 chat_service 的 ensureDatasourceActive 调用 ⇒ 本用例必失败。
    """
    ds = _datasource()
    ds.id = 880004
    ds.is_active = False
    service = _buildService(
        llm=_PipelineLlm(),
        ontology=_FakeOntology(hits=[], allClasses=[]),
    )
    # _buildService 的 _FakeDatasource 只认 _datasource()（id=1）⇒ 用不匹配 id
    # 走不到守卫；直接构造指向停用源的假数据源服务。
    service._datasource = _FakeDatasource(ds)  # noqa: SLF001（集成测试注入桩）

    dto = ChatRequest(
        sessionId="c-inactive-guard", question="供应商收货数量",
        datasourceId=880004,
    )
    with pytest.raises(DataSourceInactiveError):
        await service._buildPipelineContext(
            dbSession, dto, needFewShot=False, needSamples=False, needDrift=False,
        )

async def test_anchor_rescue_skip_scene_lines_log_at_warning(
    dbSession, caplog,
) -> None:
    """scene=anchor_rescue_* 两条观测痕迹必须是 **warning 级**。

    生产 `LOG_LEVEL=WARNING`：这两行若停在 info 级则永远看不见 ⇒
    「锚定救援是否跳过」成为观测盲区（2026-11-20 验收挂账 ⑧）。
    升 warning 不破坏回退率聚合——聚合按含 ``reason=`` 的行取键，
    本行是 ``scene=`` 不是 ``reason=``，不会被重复计数。

    覆盖两条跳过路径：
    - ``anchor_rescue_unscoped``：候选集未按数据源收窄（未选数据源）；
    - ``anchor_rescue_weak``：唯一 2 字弱命中 ⇒ 证据不足不收窄。
    """
    import logging

    caplog.set_level(logging.DEBUG, logger="app.services.chat_recall")

    # ── 路径 1：unscoped（未选数据源 ⇒ 候选集未收窄）──
    supplier = OntologyClass(
        class_name="DIM_SUPPLIER", class_alias="供应商主数据",
        source_table="DIM_SUPPLIER")
    receipt = OntologyClass(
        class_name="RECEIPT", class_alias="收货单", source_table="RECEIPT")
    for c in (supplier, receipt):
        dbSession.add(c)
    await dbSession.flush()
    ghostHit = SimpleNamespace(id=supplier.id + 1000000, score=0.9)
    service = _recallService(_FakeOntology(hits=[ghostHit], allClasses=[supplier, receipt]))

    await service.classifyAndRecall(
        dbSession, "公司目前有多少供应商", sessionId=None, needRecall=True,
    )

    unscoped = [
        r for r in caplog.records
        if "scene=anchor_rescue_unscoped" in r.getMessage()
    ]
    assert len(unscoped) == 1, "unscoped 跳过必须恰好打一行 scene= 痕迹"
    assert unscoped[0].levelno == logging.WARNING, (
        "scene=anchor_rescue_unscoped 必须是 warning 级（生产 LOG_LEVEL=WARNING 可见）"
    )

    # ── 路径 2：weak（已收窄，但唯一命中是 2 字弱匹配）──
    ds = _datasource()
    ds.id = 880002
    ds.name = "WEAK_SRC"
    dbSession.add(ds)
    dbSession.add(SchemaCache(
        datasource_id=880002, schema_name="WEAK_SRC",
        schema_data=[{"table_name": "DIM_COMPANY", "owner": "WEAK_SRC", "columns": []}],
        schema_version="t1",
    ))
    await dbSession.flush()
    company = OntologyClass(
        class_name="DIM_COMPANY", class_alias="集团公司",
        source_table="DIM_COMPANY")
    dbSession.add(company)
    await dbSession.flush()
    ghostHit2 = SimpleNamespace(id=company.id + 1000000, score=0.9)
    service2 = _recallService(_FakeOntology(hits=[ghostHit2], allClasses=[company]))

    result = await service2.classifyAndRecall(
        dbSession, "公司有多少", sessionId=None,
        needRecall=True, datasourceId=880002,
    )

    # 「公司」2 字弱命中 ⇒ 救援不接管 ⇒ 保留宽窗 fallback
    assert result.recallInfo.mode == "fallback"
    weak = [
        r for r in caplog.records
        if "scene=anchor_rescue_weak" in r.getMessage()
    ]
    assert len(weak) == 1, "weak 跳过必须恰好打一行 scene= 痕迹"
    assert weak[0].levelno == logging.WARNING, (
        "scene=anchor_rescue_weak 必须是 warning 级（生产 LOG_LEVEL=WARNING 可见）"
    )


@pytest.mark.asyncio
async def test_dimension_hint_dim_pull_stays_within_datasource(dbSession) -> None:
    """I1 守卫：维度词触发的 DIM 全量拉取必须与**已过滤**候选集取 id 交集。

    事故同路径：问句含 `_DIMENSION_HINTS` 任一词（「名称」极常见）⇒
    dimension_hint=True ⇒ `_fetchAllDimClasses` 直查 `source_table LIKE 'DIM_%'`
    （不过数据源、不受已过滤 allClasses 约束）⇒ 跨源 DIM 类进 schema ⇒
    planner 可选中 ⇒ ORA-00942 同形。

    修法：dim_classes 与过滤后的 allClasses 取 id 交集（保留「DIM 全拉」语义，
    只限定在本源）。去掉交集即红。
    """
    ds = _datasource()
    ds.id = 880002
    ds.name = "DIM_SRC"
    dbSession.add(ds)
    dbSession.add(SchemaCache(
        datasource_id=880002, schema_name="DIM_SRC",
        schema_data=[{"table_name": "DIM_SUPPLIER", "owner": "DIM_SRC", "columns": []}],
        schema_version="t1",
    ))
    await dbSession.flush()
    # 本源真 DIM 类 + 跨源幽灵 DIM 类，两者都落库 ⇒ _fetchAllDimClasses 会把两者都捞到
    real = OntologyClass(
        class_name="DIM_SUPPLIER", source_table="DIM_SUPPLIER")
    ghostDim = OntologyClass(
        class_name="DIM_OTHER_SRC", source_table="DIM_OTHER_SRC")
    for c in (real, ghostDim):
        dbSession.add(c)
    await dbSession.flush()
    # 候选集含幽灵类 ⇒ 跨源过滤会把它剔掉（allClasses 过滤后只剩 real）
    fakeOntology = _FakeOntology(hits=[_hit(real)], allClasses=[real, ghostDim])
    service = _recallService(fakeOntology)

    result = await service.classifyAndRecall(
        dbSession, "供应商名称有哪些", sessionId=None,
        needRecall=True, datasourceId=880002,
    )

    names = [c.class_name for c in result.classes]
    assert "DIM_SUPPLIER" in names, "本源 DIM 类应被维度词拉进候选"
    assert "DIM_OTHER_SRC" not in names, "跨源 DIM 类被维度词全量拉取绕过了数据源过滤"


@pytest.mark.asyncio
async def test_multi_owner_schema_cache_union_keeps_each_owner_class(dbSession) -> None:
    """M5 集成：同一 datasource 下**两条** schema_cache 行（不同 owner）⇒
    两个 owner 的类都不被误杀。

    生产是 Oracle 多 owner（`schema_cache` 按 (datasource_id, schema_name) 一行一
    owner）⇒ 「多行取并集」是「不误杀」的核心：只认第一行会把另一个 owner 的
    全部类硬过滤掉（静默剔除 ⇒ planner 看不到真实表）。
    """
    ds = _datasource()
    ds.id = 880003
    ds.name = "MULTI_OWNER"
    dbSession.add(ds)
    dbSession.add(SchemaCache(
        datasource_id=880003, schema_name="THBI",
        schema_data=[{"table_name": "DIM_SUPPLIER", "owner": "THBI", "columns": []}],
        schema_version="t1",
    ))
    dbSession.add(SchemaCache(
        datasource_id=880003, schema_name="ZJTH",
        schema_data=[{"table_name": "MAIN_DATA_FOO", "owner": "ZJTH", "columns": []}],
        schema_version="t2",
    ))
    await dbSession.flush()
    # 本源两个 owner 的类：裸名写法 + owner 限定名写法各一（两种写法都该命中）
    supplier = OntologyClass(class_name="DIM_SUPPLIER", source_table="DIM_SUPPLIER")
    foo = OntologyClass(class_name="MAIN_DATA_FOO", source_table="ZJTH.MAIN_DATA_FOO")
    # 跨源幽灵类：两个 owner 的清单里都没有
    ghost = OntologyClass(class_name="MAIN_DATA_SUPPLIER", source_table="main_data_supplier")
    for c in (supplier, foo, ghost):
        dbSession.add(c)
    await dbSession.flush()
    fakeOntology = _FakeOntology(
        hits=[_hit(supplier), _hit(foo), _hit(ghost)],
        allClasses=[supplier, foo, ghost],
    )
    service = _recallService(fakeOntology)

    result = await service.classifyAndRecall(
        dbSession, "公司目前有多少供应商", sessionId=None,
        needRecall=True, datasourceId=880003,
    )

    names = [c.class_name for c in result.classes]
    assert "DIM_SUPPLIER" in names, "THBI owner 的类被误杀"
    assert "MAIN_DATA_FOO" in names, "ZJTH owner 的类被误杀（多行未取并集）"
    assert "MAIN_DATA_SUPPLIER" not in names, "跨源幽灵类未被过滤"
    assert result.recallInfo.datasourceFiltered == 1


# ---------------------------------------------------------------------------
# 2026-11-20 Gap A 根因修复（Harness/changes/2026-11-19-recall-milvus-local-scope）：
# 向量检索窗口收敛到本地类 id（作用域推进 Milvus expr）。
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_class_id_scope_narrows_vector_window_to_local_classes(
    dbSession,
) -> None:
    """Gap A 集成守卫：作用域生效 ⇒ 向量窗口只含本地类（跨源类不再挤掉 topK 名额）。

    生产实证（2026-11-19）：候选集已按数据源收窄到 94 个本地类，但向量 top20
    全落在跨源/墓碑类上 ⇒ 能解析到本地类的命中为 **0** ⇒ ``no_match`` 早退
    ⇒ 召回裁剪被架空（Gap B 的锚定救援只是止血）。

    根因：数据源过滤只在**应用侧候选集**生效，向量检索打的是 Milvus **全局**
    集合 ⇒ 窗口与候选集不同口径。

    本用例用「窗口模拟」替身复现该症状（替身按作用域重新取窗口，模拟
    Milvus ``expr`` 过滤后的行为）：
    - 无作用域 ⇒ 返回被跨源类占满的窗口（本地类挤不进）⇒ 命中解析不出本地类；
    - 有作用域 ⇒ 窗口内只剩本地类 ⇒ 命中解析得出 ⇒ 走正常裁剪路径。
    """
    ds = _datasource()
    ds.id = 880004
    ds.name = "SCOPE_SRC"
    dbSession.add(ds)
    dbSession.add(SchemaCache(
        datasource_id=880004, schema_name="SCOPE_SRC",
        schema_data=[{"table_name": "DIM_SUPPLIER", "owner": "SCOPE_SRC", "columns": []}],
        schema_version="t1",
    ))
    await dbSession.flush()
    local = OntologyClass(
        class_name="DIM_SUPPLIER", class_alias="供应商主数据",
        source_table="DIM_SUPPLIER")
    ghost = OntologyClass(
        class_name="MAIN_DATA_SUPPLIER", class_alias="供应商主数据",
        source_table="main_data_supplier")
    for c in (local, ghost):
        dbSession.add(c)
    await dbSession.flush()

    class _WindowOntology(_FakeOntology):
        """模拟 Milvus 窗口：作用域内重新取 topK（作用域为空集 ⇒ 恒空）。"""

        def __init__(self, *, crossHits, localHits, allClasses) -> None:  # noqa: ANN001, ANN003
            super().__init__(hits=[], allClasses=allClasses)
            self._crossHits = list(crossHits)
            self._localHits = list(localHits)

        async def searchByKeyword(  # noqa: ANN001
            self, query, *, topK=5, typeFilter=None, classOntologyIds=None
        ) -> list:
            self._scopeCalls.append(classOntologyIds)
            if classOntologyIds is None:
                # 全局窗口：跨源类占满 ⇒ 本地类挤不进（今天的症状）
                return list(self._crossHits)
            allowed = set(classOntologyIds)
            pool = [
                hit for hit in self._crossHits + self._localHits
                if hit.id in allowed
            ]
            return pool[:topK]

    fakeOntology = _WindowOntology(
        crossHits=[_hit(ghost)],
        localHits=[_hit(local)],
        allClasses=[local, ghost],
    )
    service = _recallService(fakeOntology)

    result = await service.classifyAndRecall(
        dbSession, "公司目前有多少供应商", sessionId=None,
        needRecall=True, datasourceId=880004,
    )

    # 作用域 = 本地类 id 集（跨源类已被数据源过滤剔除，不进作用域）
    assert fakeOntology._scopeCalls == [[local.id]]
    # 窗口内只有本地类 ⇒ 命中解析得出 ⇒ 走正常裁剪（不是 no_match 早退/救援）
    assert [c.class_name for c in result.classes] == ["DIM_SUPPLIER"]
    assert result.recallInfo.mode == "recall"
    assert result.recallInfo.datasourceFiltered == 1
