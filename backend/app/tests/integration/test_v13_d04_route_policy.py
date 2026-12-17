"""D04 · P1-07 路由策略（V1.3）—— 真实 PostgreSQL + 完整 API 链路。

任务书 D04.02 / §4 验收矩阵：

- **P1-07.X01**　同一请求命中旧亲和模型但授权已撤 ⇒ 排除旧模型；无许可时受控拒绝
- **P1-07.X02**　超预算且最便宜模型禁止外发 ⇒ 软预算仅在合规集合降级
- **P1-07.V13-01**　未授权外部请求 **0 次**，同能力降级，重试有界

核心断言口径：**「模拟供应商计数必须为 0」** —— 受控数据 + 空授权名单时，
provider 替身被调用的次数必须是 0（不是「调用了但被拒绝」）。

不使用 sqlite、不直接调 service：全部经 ``POST /api/v1/chat``。
"""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select

from app.config import Settings
from app.domain.models import (
    DataSource,
    LlmConfig,
    OntologyClass,
    OntologyProperty,
    SessionTokenUsage,
)
from app.infrastructure.security.crypto import encryptApiKey
from app.models.system_config import SystemConfig
from app.services.model_router_service import ModelRouterService
from app.tests.integration.test_chat_api import (
    _chat_payload,
    _FakeAdapter,
    _PipelineLlm,
    _StubEmbeddingService,
)

EXTERNAL_ENDPOINT = "https://api.deepseek.com/v1"
INTERNAL_ENDPOINT = "http://localhost:11434/v1"


# ---------------------------------------------------------------------------
# Arrange 辅助
# ---------------------------------------------------------------------------


async def _seedModel(
    session,
    *,
    modelName: str,
    capability: str = "chat",
    provider: str = "openai_compatible_proxy",
    endpoint: str | None = EXTERNAL_ENDPOINT,
    costInput: float = 0.002,
) -> LlmConfig:
    config = LlmConfig(
        model_name=modelName,
        provider=provider,
        api_endpoint=endpoint,
        api_key_encrypted=encryptApiKey("sk-test-secret"),
        cost_per_1k_input=Decimal(str(costInput)),
        cost_per_1k_output=Decimal(str(costInput * 2)),
        cost_threshold=Decimal("100"),
        is_active=True,
        capability_type=capability,
    )
    session.add(config)
    await session.commit()
    await session.refresh(config)
    return config


async def _seedDatasource(session, *, controlled: bool) -> DataSource:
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


async def _seedOntologyClass(session) -> OntologyClass:
    cls = OntologyClass(
        class_name="PRECEIPT",
        class_alias="收货单",
        source_table="ZJTH.PRECEIPT",
        properties=[
            OntologyProperty(property_name="NAME", data_type="STRING", source_column="NAME"),
            OntologyProperty(property_name="QTY", data_type="DECIMAL", source_column="QTY"),
        ],
    )
    session.add(cls)
    await session.commit()
    await session.refresh(cls)
    return cls


async def _setAllowlist(session, value: str | None) -> None:
    """写 / 删 ``system_config.LLM_CONTROLLED_DATA_ALLOWED_MODELS``。"""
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
                description="受控数据授权名单（P1-07）",
            )
        )
    else:
        existing.value = value
    await session.commit()


class _CountingLlm:
    """会**计数**的 provider 替身（验证「未授权外部请求 0 次」）。"""

    def __init__(self) -> None:
        self.calls = 0

    async def complete(self, messages: list, **kwargs) -> object:
        self.calls += 1
        return await _PipelineLlm().complete(messages, **kwargs)


class _FixedRng:
    """固定返回 0.0 的随机数（让加权选择确定性地取候选池第一个）。"""

    def random(self) -> float:
        return 0.0


def _installChatFakes(
    monkeypatch,
    *,
    llm: _CountingLlm,
    budget: float = 100,
    affinityTurns: int = 0,
) -> None:
    """装**真实**路由器 + 会计数的 LLM 替身。

    ⚠️ 不替换 ``_modelRouter``：许可交集正是在路由器里生效的，
    换成假路由就测不到契约本身。
    """
    import app.api.v1.chat as chat_module

    router = ModelRouterService(
        settings=Settings(SESSION_BUDGET=budget),
        affinityTurns=affinityTurns,
        rng=_FixedRng(),
    )
    monkeypatch.setattr(chat_module._service, "_modelRouter", router)
    monkeypatch.setattr(chat_module._service, "_llmFactory", lambda c: llm)
    monkeypatch.setattr(
        chat_module._service, "_adapterProvider", lambda dsId, ds: _FakeAdapter()
    )
    monkeypatch.setattr(chat_module._service, "_embedding", _StubEmbeddingService())


# ---------------------------------------------------------------------------
# V13-01：未授权外部请求 0 次
# ---------------------------------------------------------------------------


class TestNoUnauthorizedExternalCall:
    async def test_empty_allowlist_makes_zero_provider_calls(
        self, client, dbSession, monkeypatch
    ) -> None:
        """受控数据 + 空授权名单 ⇒ 403，且 provider 替身被调用 **0 次**。"""
        await _seedModel(dbSession, modelName="ext-only")
        ds = await _seedDatasource(dbSession, controlled=True)
        await _seedOntologyClass(dbSession)
        await _setAllowlist(dbSession, None)
        llm = _CountingLlm()
        _installChatFakes(monkeypatch, llm=llm)

        resp = await client.post(
            "/api/v1/chat", json=_chat_payload("各供应商收货量", ds.id)
        )

        assert resp.status_code == 403, resp.text
        assert llm.calls == 0, f"未授权外部模型不得被调用，实际 {llm.calls} 次"
        body = resp.json()
        assert body["details"]["code"] == "CONTROLLED_DATA_MODEL_DENIED"

    async def test_no_candidate_makes_zero_provider_calls(
        self, client, dbSession, monkeypatch
    ) -> None:
        """候选池里没有 chat 能力模型 ⇒ 明确失败，且 provider 调用 0 次。"""
        await _seedModel(dbSession, modelName="vec-model", capability="embedding")
        ds = await _seedDatasource(dbSession, controlled=False)
        await _seedOntologyClass(dbSession)
        llm = _CountingLlm()
        _installChatFakes(monkeypatch, llm=llm)

        resp = await client.post(
            "/api/v1/chat", json=_chat_payload("各供应商收货量", ds.id)
        )

        assert resp.status_code == 503, resp.text
        assert llm.calls == 0, f"无候选时不得调用任何模型，实际 {llm.calls} 次"


# ---------------------------------------------------------------------------
# X01：旧亲和模型但授权已撤
# ---------------------------------------------------------------------------


class TestAffinityRevocation:
    async def test_revoked_affinity_model_is_not_reused(
        self, client, dbSession, monkeypatch
    ) -> None:
        """X01：第 1 轮用 A；撤销 A 的授权后，第 2 轮（同一会话 ⇒ 有亲和）不得再用 A。

        ⚠️ 亲和窗口按**计量行数**计（``getSessionTurnCount`` 数的是 usage 行，
        而一轮 chat 会落 4 行：plan / sql / chart / answer）⇒ 这里把窗口放大到
        100，确保第 2 轮确实走**亲和分支**（否则测的是加权选择而不是亲和）。
        """
        await _seedModel(dbSession, modelName="model-a")
        await _seedModel(dbSession, modelName="model-b", costInput=0.004)
        ds = await _seedDatasource(dbSession, controlled=True)
        await _seedOntologyClass(dbSession)
        await _setAllowlist(dbSession, "model-a,model-b")
        llm = _CountingLlm()
        _installChatFakes(monkeypatch, llm=llm, affinityTurns=100)

        first = await client.post(
            "/api/v1/chat", json=_chat_payload("各供应商收货量", ds.id, "aff-s1")
        )
        assert first.status_code == 200, first.text
        assert first.json()["modelName"] == "model-a"

        firstRows = list(
            (
                await dbSession.execute(
                    select(SessionTokenUsage)
                    .where(SessionTokenUsage.session_id == "aff-s1")
                    .order_by(SessionTokenUsage.id)
                )
            )
            .scalars()
            .all()
        )
        assert firstRows, "第 1 轮必须落计量行"
        lastFirstId = max(r.id for r in firstRows)

        # 撤销 A 的授权（名单里只剩 B）
        await _setAllowlist(dbSession, "model-b")
        callsBefore = llm.calls

        second = await client.post(
            "/api/v1/chat", json=_chat_payload("各供应商收货量", ds.id, "aff-s1")
        )

        assert second.status_code == 200, second.text
        assert second.json()["modelName"] == "model-b", "被撤授权的旧亲和模型不得沿用"
        assert llm.calls > callsBefore

        secondRows = list(
            (
                await dbSession.execute(
                    select(SessionTokenUsage)
                    .where(
                        SessionTokenUsage.session_id == "aff-s1",
                        SessionTokenUsage.id > lastFirstId,
                    )
                    .order_by(SessionTokenUsage.id)
                )
            )
            .scalars()
            .all()
        )
        assert secondRows, "第 2 轮必须落计量行"
        assert {r.model_name for r in secondRows} == {"model-b"}, (
            "第 2 轮不得再产生 model-a 的计量行"
        )

    async def test_revoked_affinity_without_any_authorized_model_is_denied(
        self, client, dbSession, monkeypatch
    ) -> None:
        """X01 极端形态：撤授权后没有任何合规模型 ⇒ 403 且 provider 调用 0 次。"""
        await _seedModel(dbSession, modelName="model-a")
        ds = await _seedDatasource(dbSession, controlled=True)
        await _seedOntologyClass(dbSession)
        await _setAllowlist(dbSession, "model-a")
        llm = _CountingLlm()
        _installChatFakes(monkeypatch, llm=llm, affinityTurns=3)

        first = await client.post(
            "/api/v1/chat", json=_chat_payload("各供应商收货量", ds.id, "aff-s2")
        )
        assert first.status_code == 200, first.text

        await _setAllowlist(dbSession, None)
        callsBefore = llm.calls

        second = await client.post(
            "/api/v1/chat", json=_chat_payload("各供应商收货量", ds.id, "aff-s2")
        )

        assert second.status_code == 403, second.text
        assert llm.calls == callsBefore, "撤授权后不得再发生任何 provider 调用"


# ---------------------------------------------------------------------------
# X02：软预算只在合规集合内降级
# ---------------------------------------------------------------------------


class TestBudgetDegradationWithinAuthorizedSet:
    async def test_over_budget_degrades_to_authorized_even_if_cheaper_is_forbidden(
        self, client, dbSession, monkeypatch
    ) -> None:
        """X02：最便宜的模型被禁外发时，预算降级只能落在合规集合内。"""
        await _seedModel(dbSession, modelName="cheap-ext", costInput=0.0001)
        await _seedModel(dbSession, modelName="allowed-ext", costInput=0.5)
        ds = await _seedDatasource(dbSession, controlled=True)
        await _seedOntologyClass(dbSession)
        await _setAllowlist(dbSession, "allowed-ext")
        llm = _CountingLlm()
        # budget=0 ⇒ 路由器确定性地走「最便宜」分支（软预算降级路径）
        _installChatFakes(monkeypatch, llm=llm, budget=0)

        resp = await client.post(
            "/api/v1/chat", json=_chat_payload("各供应商收货量", ds.id)
        )

        assert resp.status_code == 200, resp.text
        assert resp.json()["modelName"] == "allowed-ext", (
            "预算降级不得挑到未授权的便宜模型"
        )
        assert llm.calls > 0
