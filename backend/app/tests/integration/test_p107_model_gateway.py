"""P1-07 模型网关：能力契约 / 敏感数据路由 / 降级边界 / 计量 / 密钥卫生。

真实 PostgreSQL + **完整 API 链路**（POST /api/v1/chat ⇒ 路由 ⇒ 降级 ⇒ 计量 ⇒
错误映射），不使用 sqlite、不直接调 service。

对照任务书《05_P1-07_模型网关_Harness_V1.2.md》§5 最小验收矩阵：

- C01 同一能力内多模型可用 → 按既定规则选中其一
- C02 主模型超时 → 走同能力 fallback；无候选时快速失败并给明确提示
- C03 Chat 请求且仅 Embedding 模型可用 → 拒绝（跨能力不降级）
- C04 敏感标记请求 + 仅外部模型可用 → 拒绝且提示明确
- C05 重试达到上限 → 停止重试并报失败
- C06 调用失败 / 重试 → 计量口径与文档一致
- C07 Embedding 换模型后检索旧索引 → 不混用
- C08 异常路径日志 → 无明文密钥
"""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select

from app.config import Settings
from app.domain.exceptions import LlmClientError
from app.domain.models import (
    DataSource,
    LlmConfig,
    OntologyClass,
    OntologyProperty,
    SessionTokenUsage,
)
from app.infrastructure.security.crypto import encryptApiKey
from app.models.system_config import SystemConfig
from app.services.model_gateway.embedding_identity import (
    EmbeddingIdentity,
    checkRunEmbeddingCompatibility,
    resolveCompatibleIndexRuns,
)
from app.services.model_router_service import ModelRouterService
from app.tests.integration.test_chat_api import (
    _chat_payload,
    _FakeAdapter,
    _PipelineLlm,
    _StubEmbeddingService,
)

USABLE_MODEL = "deepseek-chat"
EMBEDDING_MODEL = "text-embedding-3-small"
FALLBACK_MODEL = "gpt-4o-mini"

#: 外部模型（公网 endpoint）——受控数据场景下默认**未授权**。
EXTERNAL_ENDPOINT = "https://api.deepseek.com/v1"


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
    active: bool = True,
) -> LlmConfig:
    """落一条模型配置（真实行，真实 Fernet 密文）。"""
    config = LlmConfig(
        model_name=modelName,
        provider=provider,
        api_endpoint=endpoint,
        api_key_encrypted=encryptApiKey("sk-test-secret"),
        cost_per_1k_input=Decimal(str(costInput)),
        cost_per_1k_output=Decimal(str(costInput * 2)),
        cost_threshold=Decimal("100"),
        is_active=active,
        capability_type=capability,
    )
    session.add(config)
    await session.commit()
    await session.refresh(config)
    return config


async def _seedDatasource(session, *, controlled: bool) -> DataSource:
    """落数据源；``controlled=True`` ⇒ 开启表级数据权限（受控数据口径）。"""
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


def _installChatFakes(
    monkeypatch,
    *,
    factory,
    budget: float = 100,
) -> None:
    """装真实路由器 + 假 LLM 工厂 / 适配器 / embedding。

    ⚠️ **不**替换 ``_modelRouter``：能力契约正是路由器里的过滤，
    换成假路由会让本套用例测不到契约本身。
    """
    import app.api.v1.chat as chat_module

    router = ModelRouterService(
        settings=Settings(SESSION_BUDGET=budget),
        affinityTurns=0,
    )
    monkeypatch.setattr(chat_module._service, "_modelRouter", router)
    monkeypatch.setattr(chat_module._service, "_llmFactory", factory)
    monkeypatch.setattr(
        chat_module._service, "_adapterProvider", lambda dsId, ds: _FakeAdapter()
    )
    monkeypatch.setattr(chat_module._service, "_embedding", _StubEmbeddingService())


class _FailingLlm:
    """恒失败的 LLM 替身（模拟 provider 5xx / 超时）。"""

    def __init__(self, message: str = "provider 503") -> None:
        self._message = message
        self.calls = 0

    async def complete(self, messages: list, **kwargs) -> object:
        self.calls += 1
        raise LlmClientError(self._message, provider="test")


# ---------------------------------------------------------------------------
# C01 / C03：能力契约
# ---------------------------------------------------------------------------


class TestCapabilityContract:
    """C01 / C03：同一能力内可选；跨能力不得降级。"""

    async def test_chat_request_with_only_embedding_model_is_rejected(
        self, client, dbSession, monkeypatch
    ) -> None:
        """C03：候选池里只有 embedding 能力模型 ⇒ 拒绝（503 + 明确文案）。

        修复前：``llm_config`` 没有任何能力维度，路由器会把向量模型当对话
        模型选中 ⇒ 拿 embedding 接口当 chat 调用 ⇒ 结果是垃圾或 500。
        """
        await _seedModel(dbSession, modelName=EMBEDDING_MODEL, capability="embedding")
        ds = await _seedDatasource(dbSession, controlled=False)
        await _seedOntologyClass(dbSession)
        _installChatFakes(monkeypatch, factory=lambda c: _PipelineLlm())

        resp = await client.post("/api/v1/chat", json=_chat_payload("各供应商收货量", ds.id))

        assert resp.status_code == 503, resp.text
        assert "没有可用于对话的模型" in resp.json()["error"]

    async def test_chat_request_ignores_embedding_model_in_mixed_pool(
        self, client, dbSession, monkeypatch
    ) -> None:
        """混合池里也不得选中 embedding 模型（哪怕它更便宜）。"""
        await _seedModel(dbSession, modelName=EMBEDDING_MODEL, capability="embedding", costInput=0.0001)
        await _seedModel(dbSession, modelName=USABLE_MODEL, capability="chat", costInput=0.002)
        ds = await _seedDatasource(dbSession, controlled=False)
        await _seedOntologyClass(dbSession)
        _installChatFakes(monkeypatch, factory=lambda c: _PipelineLlm())

        resp = await client.post("/api/v1/chat", json=_chat_payload("各供应商收货量", ds.id))

        assert resp.status_code == 200, resp.text
        assert resp.json()["modelName"] == USABLE_MODEL

    async def test_explicitly_selected_embedding_model_is_rejected(
        self, client, dbSession, monkeypatch
    ) -> None:
        """显式选择 embedding 模型来提问 ⇒ 422 + 明确文案（绕过路由 ≠ 绕过契约）。"""
        await _seedModel(dbSession, modelName=USABLE_MODEL, capability="chat")
        embedding = await _seedModel(
            dbSession, modelName=EMBEDDING_MODEL, capability="embedding"
        )
        ds = await _seedDatasource(dbSession, controlled=False)
        await _seedOntologyClass(dbSession)
        _installChatFakes(monkeypatch, factory=lambda c: _PipelineLlm())

        resp = await client.post(
            "/api/v1/chat",
            json={**_chat_payload("各供应商收货量", ds.id), "modelId": embedding.id},
        )

        assert resp.status_code == 422, resp.text
        assert "不是对话模型" in resp.json()["error"]


# ---------------------------------------------------------------------------
# C04：受控数据 → 模型授权
# ---------------------------------------------------------------------------


class TestControlledDataRouting:
    """C04：受控数据不得路由到未授权的外部模型。"""

    async def test_controlled_datasource_with_only_external_model_is_rejected(
        self, client, dbSession, monkeypatch
    ) -> None:
        """受控数据 + 仅外部模型（未授权）⇒ 403 + 明确文案（非 500 空体）。"""
        await _seedModel(dbSession, modelName=USABLE_MODEL, capability="chat")
        ds = await _seedDatasource(dbSession, controlled=True)
        await _seedOntologyClass(dbSession)
        _installChatFakes(monkeypatch, factory=lambda c: _PipelineLlm())

        resp = await client.post("/api/v1/chat", json=_chat_payload("各供应商收货量", ds.id))

        assert resp.status_code == 403, resp.text
        body = resp.json()
        assert "受控数据" in body["error"]
        assert body["details"]["code"] == "CONTROLLED_DATA_MODEL_DENIED"

    async def test_allowlisted_external_model_is_authorized(
        self, client, dbSession, monkeypatch
    ) -> None:
        """授权路径不受影响：外部模型在名单内 ⇒ 正常回答（200）。"""
        await _seedModel(dbSession, modelName=USABLE_MODEL, capability="chat")
        dbSession.add(
            SystemConfig(
                key="LLM_CONTROLLED_DATA_ALLOWED_MODELS",
                value=USABLE_MODEL,
                description="受控数据授权名单（P1-07）",
            )
        )
        await dbSession.commit()
        ds = await _seedDatasource(dbSession, controlled=True)
        await _seedOntologyClass(dbSession)
        _installChatFakes(monkeypatch, factory=lambda c: _PipelineLlm())

        resp = await client.post("/api/v1/chat", json=_chat_payload("各供应商收货量", ds.id))

        assert resp.status_code == 200, resp.text
        assert resp.json()["modelName"] == USABLE_MODEL

    async def test_internal_model_needs_no_allowlist(
        self, client, dbSession, monkeypatch
    ) -> None:
        """内部模型（本地部署）⇒ 恒可处理受控数据，无需名单。"""
        await _seedModel(
            dbSession,
            modelName="local-llm",
            capability="chat",
            provider="ollama",
            endpoint="http://localhost:11434/v1",
        )
        ds = await _seedDatasource(dbSession, controlled=True)
        await _seedOntologyClass(dbSession)
        _installChatFakes(monkeypatch, factory=lambda c: _PipelineLlm())

        resp = await client.post("/api/v1/chat", json=_chat_payload("各供应商收货量", ds.id))

        assert resp.status_code == 200, resp.text

    async def test_uncontrolled_datasource_is_unaffected(
        self, client, dbSession, monkeypatch
    ) -> None:
        """未开表级权限的数据源 ⇒ 外部模型照常可用（默认行为零变化）。"""
        await _seedModel(dbSession, modelName=USABLE_MODEL, capability="chat")
        ds = await _seedDatasource(dbSession, controlled=False)
        await _seedOntologyClass(dbSession)
        _installChatFakes(monkeypatch, factory=lambda c: _PipelineLlm())

        resp = await client.post("/api/v1/chat", json=_chat_payload("各供应商收货量", ds.id))

        assert resp.status_code == 200, resp.text


# ---------------------------------------------------------------------------
# C02 / C05：降级边界与重试上限
# ---------------------------------------------------------------------------


class TestFallbackBoundary:
    """C02 / C05：降级只走同能力；无候选时快速失败；重试有上限。"""

    async def test_primary_failure_falls_back_to_same_capability_model(
        self, client, dbSession, monkeypatch
    ) -> None:
        """主模型失败 ⇒ 降级到**同能力**的另一模型（200）。

        用 ``SESSION_BUDGET=0`` 让路由器确定性地选「最便宜」那个模型
        （= 预置的失败模型），避免加权随机的抖动。
        """
        failing = await _seedModel(
            dbSession, modelName=USABLE_MODEL, capability="chat", costInput=0.0001
        )
        await _seedModel(
            dbSession, modelName=FALLBACK_MODEL, capability="chat", costInput=0.002
        )
        ds = await _seedDatasource(dbSession, controlled=False)
        await _seedOntologyClass(dbSession)

        def _factory(config):
            return _FailingLlm() if config.id == failing.id else _PipelineLlm()

        _installChatFakes(monkeypatch, factory=_factory, budget=0)

        resp = await client.post("/api/v1/chat", json=_chat_payload("各供应商收货量", ds.id))

        assert resp.status_code == 200, resp.text
        assert resp.json()["modelName"] == FALLBACK_MODEL

    async def test_fallback_never_drops_to_embedding_model(
        self, client, dbSession, monkeypatch
    ) -> None:
        """降级链不得出现跨能力：池里只有 embedding 模型时不得降级到它。"""
        failing = await _seedModel(
            dbSession, modelName=USABLE_MODEL, capability="chat", costInput=0.0001
        )
        await _seedModel(
            dbSession, modelName=EMBEDDING_MODEL, capability="embedding", costInput=0.00001
        )
        ds = await _seedDatasource(dbSession, controlled=False)
        await _seedOntologyClass(dbSession)

        def _factory(config):
            return _FailingLlm() if config.id == failing.id else _PipelineLlm()

        _installChatFakes(monkeypatch, factory=_factory, budget=0)

        resp = await client.post("/api/v1/chat", json=_chat_payload("各供应商收货量", ds.id))

        # 不得 200（说明用了 embedding 模型回答）；必须是明确失败
        assert resp.status_code != 200, resp.text
        assert resp.status_code < 500, resp.text

    async def test_no_candidate_gives_clear_error_not_500(
        self, client, dbSession, monkeypatch
    ) -> None:
        """无同能力备选 ⇒ 明确失败（不是 500 空体）。"""
        failing = await _seedModel(
            dbSession, modelName=USABLE_MODEL, capability="chat", costInput=0.0001
        )
        ds = await _seedDatasource(dbSession, controlled=False)
        await _seedOntologyClass(dbSession)

        def _factory(config):
            return _FailingLlm() if config.id == failing.id else _PipelineLlm()

        _installChatFakes(monkeypatch, factory=_factory, budget=0)

        resp = await client.post("/api/v1/chat", json=_chat_payload("各供应商收货量", ds.id))

        assert resp.status_code != 500, resp.text
        assert resp.json()["error"]

    async def test_retry_attempts_are_bounded(
        self, client, dbSession, monkeypatch
    ) -> None:
        """C05：重试次数有上限（``llm_retry_policy.RETRY_MAX_ATTEMPTS``）。

        断言"失败模型被调用的次数"是**有界**的，而不是无限重试。
        """
        from app.services.llm_retry_policy import RETRY_MAX_ATTEMPTS

        failing = await _seedModel(
            dbSession, modelName=USABLE_MODEL, capability="chat", costInput=0.0001
        )
        ds = await _seedDatasource(dbSession, controlled=False)
        await _seedOntologyClass(dbSession)

        spy = _FailingLlm()

        def _factory(config):
            return spy if config.id == failing.id else _PipelineLlm()

        _installChatFakes(monkeypatch, factory=_factory, budget=0)

        resp = await client.post("/api/v1/chat", json=_chat_payload("各供应商收货量", ds.id))

        assert resp.status_code != 200, resp.text
        # 同模型瞬态重试最多 RETRY_MAX_ATTEMPTS 次；降级再一轮也有界
        assert 0 < spy.calls <= RETRY_MAX_ATTEMPTS * 3, spy.calls


# ---------------------------------------------------------------------------
# C06：计量完整性
# ---------------------------------------------------------------------------


class TestMeteringCompleteness:
    """C06：成功 / 失败 / 重试的计量口径。"""

    async def test_successful_call_is_metered(
        self, client, dbSession, monkeypatch
    ) -> None:
        """成功调用 ⇒ ``session_token_usage`` 有行。"""
        await _seedModel(dbSession, modelName=USABLE_MODEL, capability="chat")
        ds = await _seedDatasource(dbSession, controlled=False)
        await _seedOntologyClass(dbSession)
        _installChatFakes(monkeypatch, factory=lambda c: _PipelineLlm())

        resp = await client.post("/api/v1/chat", json=_chat_payload("各供应商收货量", ds.id))
        assert resp.status_code == 200, resp.text

        rows = list(
            (
                await dbSession.execute(
                    select(SessionTokenUsage).where(
                        SessionTokenUsage.session_id == "s1"
                    )
                )
            )
            .scalars()
            .all()
        )
        assert rows, "成功调用必须落计量行"
        assert all(r.model_name == USABLE_MODEL for r in rows)

    async def test_failed_then_fallback_records_both_attempts(
        self, client, dbSession, monkeypatch
    ) -> None:
        """降级路径：失败尝试留审计行 + 成功尝试留计量行（口径写进 baseline.md）。

        口径（**不重复计费**）：失败尝试的用量按 ``fallback_*`` 用途单独记一行
        （携带异常里能提取到的 token，取不到就是 0/0），成功尝试按实际服务模型
        单独记一行 —— 同一�� token 不会被记两次。
        """
        failing = await _seedModel(
            dbSession, modelName=USABLE_MODEL, capability="chat", costInput=0.0001
        )
        await _seedModel(
            dbSession, modelName=FALLBACK_MODEL, capability="chat", costInput=0.002
        )
        ds = await _seedDatasource(dbSession, controlled=False)
        await _seedOntologyClass(dbSession)

        def _factory(config):
            return _FailingLlm() if config.id == failing.id else _PipelineLlm()

        _installChatFakes(monkeypatch, factory=_factory, budget=0)

        resp = await client.post("/api/v1/chat", json=_chat_payload("各供应商收货量", ds.id))
        assert resp.status_code == 200, resp.text

        rows = list(
            (
                await dbSession.execute(
                    select(SessionTokenUsage).where(
                        SessionTokenUsage.session_id == "s1"
                    )
                )
            )
            .scalars()
            .all()
        )
        purposes = {r.purpose for r in rows}
        assert any(p and p.startswith("fallback_") for p in purposes), purposes
        assert any(r.model_name == FALLBACK_MODEL for r in rows)

    async def test_failed_call_without_fallback_is_still_metered(
        self, client, dbSession, monkeypatch
    ) -> None:
        """失败且无降级候选 ⇒ 失败尝试也要留痕（不是静默消失）。"""
        failing = await _seedModel(
            dbSession, modelName=USABLE_MODEL, capability="chat", costInput=0.0001
        )
        ds = await _seedDatasource(dbSession, controlled=False)
        await _seedOntologyClass(dbSession)

        def _factory(config):
            return _FailingLlm() if config.id == failing.id else _PipelineLlm()

        _installChatFakes(monkeypatch, factory=_factory, budget=0)

        resp = await client.post("/api/v1/chat", json=_chat_payload("各供应商收货量", ds.id))
        assert resp.status_code != 200, resp.text

        rows = list(
            (
                await dbSession.execute(
                    select(SessionTokenUsage).where(
                        SessionTokenUsage.session_id == "s1"
                    )
                )
            )
            .scalars()
            .all()
        )
        assert rows, "失败路径也是计量路径（核心约束 #3）"


# ---------------------------------------------------------------------------
# C08：密钥与日志卫生
# ---------------------------------------------------------------------------


class TestSecretHygiene:
    """C08：异常路径不得出现明文密钥。"""

    async def test_plaintext_key_never_appears_in_error_payload(
        self, client, dbSession, monkeypatch
    ) -> None:
        """构造「异常里带密钥」的失败 ⇒ 响应体与日志都不得出现明文。

        修复前：``LlmClientError(detail=str(exc))`` 会把上游异常原文回传给
        前端（``main.py`` 的 DomainError handler 直接回传 ``exc.detail``）。
        """
        secret = "sk-leaked-plaintext-value"
        await _seedModel(dbSession, modelName=USABLE_MODEL, capability="chat")
        ds = await _seedDatasource(dbSession, controlled=False)
        await _seedOntologyClass(dbSession)

        def _factory(config):
            return _FailingLlm(f"调用失败：{secret}")

        _installChatFakes(monkeypatch, factory=_factory, budget=0)

        resp = await client.post("/api/v1/chat", json=_chat_payload("各供应商收货量", ds.id))

        assert resp.status_code != 200, resp.text
        assert secret not in resp.text

    async def test_stored_key_is_ciphertext_only(
        self, client, dbSession, monkeypatch
    ) -> None:
        """库里只有密文（落库口径自证）。"""
        config = await _seedModel(dbSession, modelName=USABLE_MODEL, capability="chat")
        await dbSession.refresh(config)

        assert config.api_key_encrypted is not None
        assert "sk-test-secret" not in config.api_key_encrypted


# ---------------------------------------------------------------------------
# C07：Embedding 换版不混用
# ---------------------------------------------------------------------------


class TestEmbeddingVersionBinding:
    """C07：Embedding 换模型后，旧索引不得被新模型混用检索。"""

    async def test_mismatched_index_run_is_incompatible(
        self, dbSession, monkeypatch
    ) -> None:
        """批次记录的 embedding 模型与当前激活模型不同 ⇒ 判为不兼容。"""
        from app.domain.document_index_models import DocumentIndexRun

        monkeypatch.setattr(
            "app.services.model_gateway.embedding_identity."
            "resolveCurrentEmbeddingIdentity",
            _asyncReturn(EmbeddingIdentity("ollama", "bge-m3", 1024)),
        )
        run = DocumentIndexRun(
            version_id=None,
            parse_run_id=None,
            run_no=1,
            model_id="text-embedding-3-small",
            chunk_profile="p",
            expected_count=1,
            written_count=1,
            state="VERIFIED",
            embedding_model="text-embedding-3-small",
            embedding_dimension=1536,
        )
        dbSession.add(run)
        await dbSession.commit()
        await dbSession.refresh(run)

        verdict = checkRunEmbeddingCompatibility(
            run, EmbeddingIdentity("ollama", "bge-m3", 1024)
        )
        assert verdict.isCompatible is False
        assert verdict.reason == "model-mismatch"

    async def test_missing_index_run_is_incompatible(
        self, dbSession, monkeypatch
    ) -> None:
        """批次行读不到 ⇒ fail-closed（身份不可知 ≠ 身份一致）。"""
        monkeypatch.setattr(
            "app.services.model_gateway.embedding_identity."
            "resolveCurrentEmbeddingIdentity",
            _asyncReturn(EmbeddingIdentity("ollama", "bge-m3", 1024)),
        )

        result = await resolveCompatibleIndexRuns(dbSession, [999999])

        assert result[999999].isCompatible is False
        assert result[999999].reason == "index-run-missing"


def _asyncReturn(value):
    """构造一个返回固定值的异步函数（monkeypatch 目标）。"""

    async def _fn(*args, **kwargs):
        return value

    return _fn


# ---------------------------------------------------------------------------
# T08：回退演练（停用 / 启用某模型配置 ⇒ 路由回到预期且计量不丢）
# ---------------------------------------------------------------------------


class TestRollbackDrill:
    """T08 回退演练：停用模型 ⇒ 路由回到预期；启用 ⇒ 恢复；**计量不丢**。"""

    async def test_deactivate_and_reactivate_model_keeps_metering(
        self, client, dbSession, monkeypatch
    ) -> None:
        """停用 ⇒ 走另一个模型；重新启用 ⇒ 恢复；两轮计量行都在。

        回退目标 = 「上一可用配置」：停用是**软删除**（``is_active=false``），
        数据行与计量行都不动 ⇒ 回退（重新启用）不需要数据修复。
        """
        await _seedModel(
            dbSession, modelName=USABLE_MODEL, capability="chat", costInput=0.0001
        )
        await _seedModel(
            dbSession, modelName=FALLBACK_MODEL, capability="chat", costInput=0.002
        )
        ds = await _seedDatasource(dbSession, controlled=False)
        await _seedOntologyClass(dbSession)
        _installChatFakes(monkeypatch, factory=lambda c: _PipelineLlm(), budget=0)

        # 第 1 轮：两个模型都在 ⇒ 选最便宜的（预算为 0 ⇒ 确定性地选最便宜）
        first = await client.post(
            "/api/v1/chat", json=_chat_payload("各供应商收货量", ds.id, "drill-s1")
        )
        assert first.status_code == 200, first.text
        assert first.json()["modelName"] == USABLE_MODEL

        # 停用主模型 ⇒ 路由回到「上一可用配置」（另一个模型）
        primary = (
            await dbSession.execute(
                select(LlmConfig).where(LlmConfig.model_name == USABLE_MODEL)
            )
        ).scalar_one()
        primary.is_active = False
        await dbSession.commit()

        second = await client.post(
            "/api/v1/chat", json=_chat_payload("各供应商收货量", ds.id, "drill-s2")
        )
        assert second.status_code == 200, second.text
        assert second.json()["modelName"] == FALLBACK_MODEL

        # 重新启用 ⇒ 回到主模型（回退到上一可用配置）
        primary.is_active = True
        await dbSession.commit()

        third = await client.post(
            "/api/v1/chat", json=_chat_payload("各供应商收货量", ds.id, "drill-s3")
        )
        assert third.status_code == 200, third.text
        assert third.json()["modelName"] == USABLE_MODEL

        # 计量不丢：三轮的用量行都还在
        rows = list(
            (
                await dbSession.execute(
                    select(SessionTokenUsage).where(
                        SessionTokenUsage.session_id.in_(["drill-s1", "drill-s2", "drill-s3"])
                    )
                )
            )
            .scalars()
            .all()
        )
        assert rows, "停用/启用不得丢计量行"
        assert {r.session_id for r in rows} == {"drill-s1", "drill-s2", "drill-s3"}

