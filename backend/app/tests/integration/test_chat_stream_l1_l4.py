"""integration tests for chat L1 KPI + L4 Agent in stream path.

RED: 流式入口未调 KPI/L4 => RED。
GREEN: 流式入口接 KPI/L4 pre-amble => GREEN。
反向断言（P0 验收硬性）：
- 用户选 datasource_B + 命中 datasource_A 固化的 KPI -> 流式帧含 warning 文案
"""
from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import KpiCatalog, KpiStatus
from app.services.kpi_match_cache import kpi_match_cache

pytestmark = pytest.mark.integration


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

CHAT_DATASOURCE_ID = 9201


def _chat_payload(
    question: str,
    datasourceId: int = CHAT_DATASOURCE_ID,
    sessionId: str | None = None,
) -> dict:
    return {
        "sessionId": sessionId or f"s-{uuid.uuid4().hex[:8]}",
        "question": question,
        "datasourceId": datasourceId,
    }


async def _seedDatasource(dbSession: AsyncSession) -> None:
    """seed 一个最小可用 DataSource（id=9201），chat 请求必填 datasourceId。"""
    from app.domain.models import DataSource

    ds = DataSource(
        id=CHAT_DATASOURCE_ID,
        name="ds-chat-l1",
        type="postgresql",
        host="localhost",
        port=5432,
        database_name="x",
        username="u",
        password_encrypted="x",
    )
    dbSession.add(ds)
    await dbSession.commit()


async def _seedKpiWithFeature(
    dbSession: AsyncSession,
    *,
    kpi_code: str,
    datasource_id: int = CHAT_DATASOURCE_ID,
    unit: str | None = None,
) -> KpiCatalog:
    """seed 一条可执行的 KPI：business_object + feature_definition + kpi_catalog。

    KPI 固化在特定 datasource，验证跨数据源 mismatch 警告。
    """
    from app.domain.models import BusinessObject, FeatureDefinition, OntologyClass

    # 0133 起 `business_object.header_class_id` NOT NULL + 唯一索引
    # （`uq_business_object_header_class`）⇒ 必须给一个**测试自有**的 header 类：
    # 不能复用 conftest 补种的 Supplier/Receipt 等（会撞唯一索引），
    # 也不能放宽 DB 约束。
    #
    # ⚠️ BO code 用**本文件专属**的 `BO_L1_STREAM_L4`（不是 `BO_L1_STREAM`）：
    # `test_stream_meta_single_frame.py` 也建 `BO_L1_STREAM`，而 CI 的
    # integration 分片是「`find | sort` + **下标 mod N**」⇒ **新增/删除/改名
    # 任何 integration 文件都会让其后所有文件轮转一位** ⇒ 两个文件一旦落进
    # 同一分片（同库）⇒ BO 主键撞车 ⇒ 变成「另一个红」。用不同 code 断掉这颗雷。
    headerClass = OntologyClass(
        class_name="L1StreamL4Header",
        source_table="t_l1_stream_l4_header",
        created_by="test",
    )
    dbSession.add(headerClass)
    await dbSession.flush()
    dbSession.add(
        BusinessObject(
            code="BO_L1_STREAM_L4",
            name="L1 流式测试对象(L4)",
            header_class_id=headerClass.id,
            primary_domain_id="PROCUREMENT",
        )
    )
    await dbSession.flush()
    KPI_SQL = "SELECT 0.954 AS otd_rate"
    dbSession.add(
        FeatureDefinition(
            feature_name=f"l1-stream-{kpi_code}",
            entity_type="BO_L1_STREAM_L4",
            feature_definition=KPI_SQL,
            calculation_logic=KPI_SQL,
            datasource_id=datasource_id,
            is_enabled=True,
        )
    )
    await dbSession.flush()
    kpi = KpiCatalog(
        kpi_code=kpi_code,
        kpi_name="供应商及时交货率",
        business_definition="供应商按时交货的订单占比",
        formula=KPI_SQL,
        unit=unit,
        status=KpiStatus.PUBLISHED.value,
        match_threshold=Decimal("0.5"),
        semantic_keywords=["otd", "供应商", "交货"],
        data_source=str(datasource_id),
    )
    dbSession.add(kpi)
    await dbSession.commit()
    await dbSession.refresh(kpi)
    return kpi


class _ScalarAdapter:
    """只回一行标量的假适配器。"""

    def __init__(self, rows: list[dict]) -> None:
        self._rows = rows

    async def execute_read_only(self, sql: str) -> list[dict]:
        return self._rows


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
async def seeded_kpi(dbSession: AsyncSession) -> dict:
    """seed datasource + KPI（含 feature，固化在 datasource_id=9201）。"""
    await _seedDatasource(dbSession)
    kpi = await _seedKpiWithFeature(
        dbSession,
        kpi_code="KPI_SUPPLIER_OTD",
        datasource_id=CHAT_DATASOURCE_ID,
        unit="%",
    )
    kpi_match_cache.onKpiChanged()
    await kpi_match_cache.warmUp(dbSession)
    return {
        "datasource_id": CHAT_DATASOURCE_ID,
        "kpi_code": kpi.kpi_code,
        "user_id": 1,  # default test user
    }


@pytest.fixture
async def seeded_user(dbSession: AsyncSession) -> dict:
    """seed datasource（无 KPI），用于 chitchat 对照组。"""
    await _seedDatasource(dbSession)
    return {
        "datasource_id": CHAT_DATASOURCE_ID,
        "user_id": 1,
    }


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


async def test_stream_kpi_match_returns_zero_llm_cost(
    client: AsyncClient,
    dbSession: AsyncSession,
    seeded_kpi: dict,
    monkeypatch,
) -> None:
    """L1 KPI 命中 -> 流式 SSE 包含 chart=KPI + routing_layer=L1 + done 帧携带 cost=0。"""
    import app.api.v1.chat as chat_module

    # monkeypatch _adapterProvider so the KPI formula executes without a real DB
    monkeypatch.setattr(
        chat_module._service,
        "_adapterProvider",
        lambda dsId, ds: _ScalarAdapter([{"otd_rate": Decimal("0.954")}]),
    )

    resp = await client.post(
        "/api/v1/chat/stream",
        json={
            "question": "KPI_SUPPLIER_OTD 这个指标是多少",
            "sessionId": "stream-test-1",
            "datasourceId": seeded_kpi["datasource_id"],
        },
        headers={"X-User-Id": str(seeded_kpi["user_id"])},
    )
    assert resp.status_code == 200, resp.text
    text = resp.text
    # SSE frames: meta + chart + [token] + done (KPI answer via token, not LLM streaming)
    assert "event: meta" in text, f"expected 'event: meta' in SSE, got: {text[:200]}"
    assert "routingLayer" in text, f"expected 'routingLayer' in meta, got: {text[:200]}"
    assert '"L1"' in text, f"expected 'L1' routing layer, got: {text[:200]}"
    assert "event: chart" in text, f"expected 'event: chart' in SSE, got: {text[:200]}"
    assert "kpi" in text, f"expected 'kpi' in chart payload, got: {text[:200]}"
    assert "event: done" in text, f"expected 'event: done' in SSE, got: {text[:200]}"
    # KPI answer must appear (chart value + token text + zero cost confirms L1 path)
    assert "0.954" in text, f"expected KPI value '0.954' in SSE, got: {text[:200]}"
    assert '"tokenCostUsd": 0.0' in text, f"expected zero cost in done event, got: {text[:200]}"


async def test_stream_kpi_datasource_mismatch_warns(
    client: AsyncClient,
    dbSession: AsyncSession,
    seeded_kpi: dict,
    monkeypatch,
) -> None:
    """KPI 固化在 datasource_A，用户选 datasource_B -> SSE 含 mismatch 警告，不静默。"""
    import app.api.v1.chat as chat_module

    monkeypatch.setattr(
        chat_module._service,
        "_adapterProvider",
        lambda dsId, ds: _ScalarAdapter([{"otd_rate": Decimal("0.954")}]),
    )

    other_ds_id = CHAT_DATASOURCE_ID + 1
    # seed the other datasource so the request is valid
    from app.domain.models import DataSource

    dbSession.add(
        DataSource(
            id=other_ds_id,
            name="ds-other",
            type="postgresql",
            host="localhost",
            port=5432,
            database_name="x",
            username="u",
            password_encrypted="x",
        )
    )
    await dbSession.commit()

    resp = await client.post(
        "/api/v1/chat/stream",
        json={
            "question": "KPI_SUPPLIER_OTD 这个指标是多少",
            "sessionId": "stream-mismatch",
            "datasourceId": other_ds_id,
        },
        headers={"X-User-Id": str(seeded_kpi["user_id"])},
    )
    assert resp.status_code == 200, resp.text
    text = resp.text
    assert "datasourceMismatch" in text, f"expected mismatch warning in SSE, got: {text[:200]}"
    assert "KPI" in text, f"expected 'KPI' in mismatch warning, got: {text[:200]}"
    # The warning must be explicit, not silent
    mismatch_indicators = ["bound to", "固化", "不一致", "mismatch", "different"]
    assert any(ind.lower() in text.lower() for ind in mismatch_indicators), (
        f"expected explicit mismatch indicator in SSE, got: {text[:300]}"
    )


async def test_stream_l4_agent_runs_when_kpi_misses(
    client: AsyncClient,
    dbSession: AsyncSession,
    seeded_user: dict,
) -> None:
    """KPI 未命中 -> L4 Agent Loop 命中 -> 流式走 agent card 帧。

    L4 is triggered by questions like '用 supplier_risk_agent 评估 100001'.
    """
    resp = await client.post(
        "/api/v1/chat/stream",
        json={
            "question": "用 supplier_risk_agent 评估供应商 100001",
            "sessionId": "stream-l4",
            "datasourceId": seeded_user["datasource_id"],
        },
        headers={"X-User-Id": str(seeded_user["user_id"])},
    )
    assert resp.status_code == 200, resp.text
    text = resp.text
    assert "agentRun" in text, f"expected agentRun in SSE, got: {text[:200]}"
    assert "event: done" in text, f"expected 'event: done' in SSE, got: {text[:200]}"


async def test_stream_chitchat_skips_l1_l4(
    client: AsyncClient,
    dbSession: AsyncSession,
    seeded_user: dict,
) -> None:
    """'你好' -> chitchat 帧，不触发 KPI/L4 预检。"""
    resp = await client.post(
        "/api/v1/chat/stream",
        json={
            "question": "你好",
            "sessionId": "stream-chitchat",
            "datasourceId": seeded_user["datasource_id"],
        },
        headers={"X-User-Id": str(seeded_user["user_id"])},
    )
    assert resp.status_code == 200, resp.text
    text = resp.text
    assert "event: meta" in text, f"expected 'event: meta' in SSE, got: {text[:200]}"
    assert "chitchat" in text.lower(), f"expected chitchat in SSE, got: {text[:200]}"
    # chitchat does NOT include routingLayer (L1/L4 is a KPI/agent concept, not chitchat)
    assert "routingLayer" not in text, (
        f"chitchat should not include 'routingLayer', got: {text[:200]}"
    )


async def test_stream_l4_preamble_emits_sql_frame(
    client: AsyncClient,
    dbSession: AsyncSession,
    seeded_user: dict,
    monkeypatch,
) -> None:
    """L4 命中且带回 final_sql 时，流式必须下发 sql 帧。

    缺陷（2026-10-31 生产实证）：L4 的最终 SQL 只写在 ChatResponse /
    session_message，SSE 只发 meta/chart/token/done ⇒ 前端拿不到 SQL，
    消息下不会出现 SqlPreview 卡片。
    """
    import app.api.v1.chat as chat_module
    from app.domain.schemas import ChatResponse

    async def _fakeL4Agent(session, dto, *, user=None):
        return ChatResponse(
            answer="[L4:answered] 5 月整体供货量并非下降。",
            intent="new_query",
            sql="SELECT 1 FROM dual",
        )

    monkeypatch.setattr(chat_module._service, "_handleNl2SqlAgent", _fakeL4Agent)

    resp = await client.post(
        "/api/v1/chat/stream",
        json={
            "question": "为什么今年5月份各供应商的供货量与往月比差距大",
            "sessionId": "stream-l4-sql",
            "datasourceId": seeded_user["datasource_id"],
        },
        headers={"X-User-Id": str(seeded_user["user_id"])},
    )

    assert resp.status_code == 200, resp.text
    text = resp.text
    assert "event: sql" in text, f"expected sql frame, got: {text[:300]}"
    assert "SELECT 1 FROM dual" in text, f"expected final sql in SSE, got: {text[:300]}"


_TRACE_FIXTURE = {
    "kind": "l4_agent_trace",
    "status": "answered",
    "iterations": 2,
    "totalMs": 1234,
    "stepCount": 2,
    "steps": [
        {
            "index": 0,
            "iteration": 0,
            "tool": "list_tables",
            "status": "ok",
            "elapsedMs": 12,
            "args": {"keyword": "supply"},
            "resultSummary": {"tableCount": 3},
        },
        {
            "index": 1,
            "iteration": 0,
            "tool": "execute_sql",
            "status": "ok",
            "elapsedMs": 880,
            "args": {"tables": ["DTL_SUPPLY"]},
            "resultSummary": {"rowCount": 12, "columnCount": 3},
        },
    ],
}


async def test_stream_l4_preamble_emits_agent_trace_frame(
    client: AsyncClient,
    dbSession: AsyncSession,
    seeded_user: dict,
    monkeypatch,
) -> None:
    """L4 带回 agent_trace 时，流式必须在 token 前下发 agent_trace 帧。"""
    import app.api.v1.chat as chat_module
    from app.domain.schemas import ChatResponse

    async def _fakeL4Agent(session, dto, *, user=None):
        return ChatResponse(
            answer="[L4:answered] 供货量并未下降。",
            intent="new_query",
            sql="SELECT 1 FROM dual",
            agent_trace=_TRACE_FIXTURE,
        )

    monkeypatch.setattr(chat_module._service, "_handleNl2SqlAgent", _fakeL4Agent)

    resp = await client.post(
        "/api/v1/chat/stream",
        json={
            "question": "为什么今年5月份各供应商的供货量与往月比差距大",
            "sessionId": "stream-l4-trace",
            "datasourceId": seeded_user["datasource_id"],
        },
        headers={"X-User-Id": str(seeded_user["user_id"])},
    )

    assert resp.status_code == 200, resp.text
    text = resp.text
    assert "event: agent_trace" in text, f"expected agent_trace frame, got: {text[:300]}"
    # 顺序契约：meta → agent_trace → sql → token（卡片先于正文）
    tracePos = text.index("event: agent_trace")
    assert text.index("event: meta") < tracePos
    assert tracePos < text.index("event: token")
    assert '"tool": "list_tables"' in text or '"tool":"list_tables"' in text


async def test_stream_l4_without_trace_emits_no_agent_trace_frame(
    client: AsyncClient,
    dbSession: AsyncSession,
    seeded_user: dict,
    monkeypatch,
) -> None:
    """无工具调用（纯文字回答）时不得下发空 agent_trace 帧（前端不出空卡）。"""
    import app.api.v1.chat as chat_module
    from app.domain.schemas import ChatResponse

    async def _fakeL4Agent(session, dto, *, user=None):
        return ChatResponse(
            answer="[L4:answered] 无需查数。",
            intent="new_query",
        )

    monkeypatch.setattr(chat_module._service, "_handleNl2SqlAgent", _fakeL4Agent)

    resp = await client.post(
        "/api/v1/chat/stream",
        json={
            "question": "为什么今年5月份各供应商的供货量与往月比差距大",
            "sessionId": "stream-l4-no-trace",
            "datasourceId": seeded_user["datasource_id"],
        },
        headers={"X-User-Id": str(seeded_user["user_id"])},
    )

    assert resp.status_code == 200, resp.text
    assert "event: agent_trace" not in resp.text, resp.text[:300]
