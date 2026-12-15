"""模型网关能力契约 / 敏感数据路由 / Embedding 身份判定（单元测试）。

P1-07.T02「跨能力不得降级」、T03「受控数据不得路由到未授权外部模型」、
T06「Embedding 换版不混用」三条契约的**可执行断言**。

这些是纯函数/纯判定，不触库不触网；落库与完整 API 链路的断言见
``app/tests/integration/test_p107_model_gateway.py``。
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.domain.enums import ModelCapability
from app.domain.exceptions import (
    ControlledDataModelDenied,
    NoModelForCapabilityError,
)
from app.domain.models import LlmConfig
from app.services.model_gateway.capability import (
    CAPABILITY_CHAT_POOL,
    capabilityOf,
    filterByCapability,
    isCapabilityCompatible,
)
from app.services.model_gateway.embedding_identity import (
    EmbeddingIdentity,
    checkRunEmbeddingCompatibility,
)
from app.services.model_gateway.sensitivity import (
    assertAuthorizedForControlledData,
    isAuthorizedForControlledData,
    isControlledDatasource,
    isInternalEndpoint,
    isInternalModel,
)
from app.services.model_router_service import ModelRouterService, RoutingContext


class FakeRng:
    """可控随机数发生器（确定性）。"""

    def __init__(self, value: float = 0.0) -> None:
        self._value = value

    def random(self) -> float:
        return self._value


def makeConfig(
    *,
    id: int,
    name: str = "gpt-4o",
    provider: str = "openai",
    endpoint: str | None = None,
    capability: str | None = "chat",
    costInput: float = 0.03,
    active: bool = True,
    weight: int = 10,
):
    """构造内存态模型配置（不落库）。"""
    return LlmConfig(
        id=id,
        model_name=name,
        provider=provider,
        api_endpoint=endpoint,
        api_key_encrypted=None,
        cost_per_1k_input=Decimal(str(costInput)),
        cost_per_1k_output=Decimal(str(costInput * 2)),
        max_input_tokens=8000,
        weight=weight,
        cost_threshold=Decimal("10"),
        is_active=active,
        capability_type=capability,
    )


class TestCapabilityContract:
    """T02：跨能力不得降级。"""

    def test_embedding_model_never_selected_for_chat(self) -> None:
        # Arrange：候选池里只有一个 embedding 能力的模型
        router = ModelRouterService(rng=FakeRng(0.0))
        embeddingOnly = makeConfig(id=1, name="text-embedding-3", capability="embedding")

        # Act + Assert：快速失败，而不是选中它
        with pytest.raises(NoModelForCapabilityError):
            router.selectModel(
                [embeddingOnly], "hi", RoutingContext(sessionId="s1")
            )

    def test_chat_model_selected_when_pool_mixed_with_embedding(self) -> None:
        # Arrange：chat + embedding 混在一个池子里
        router = ModelRouterService(rng=FakeRng(0.0))
        chatModel = makeConfig(id=1, name="gpt-4o", capability="chat", costInput=0.03)
        embeddingModel = makeConfig(
            id=2, name="text-embedding-3", capability="embedding", costInput=0.001,
        )

        # Act
        selected = router.selectModel(
            [embeddingModel, chatModel], "hi", RoutingContext(sessionId="s1")
        )

        # Assert：绝不能选到更便宜的 embedding 模型
        assert selected.id == 1

    def test_fallback_never_returns_other_capability_model(self) -> None:
        # Arrange：主模型是 chat；池里另有一个 embedding 模型
        router = ModelRouterService(rng=FakeRng(0.0))
        primary = makeConfig(id=1, name="gpt-4o", capability="chat")
        embeddingModel = makeConfig(
            id=2, name="text-embedding-3", capability="embedding", costInput=0.001,
        )

        # Act
        fallback = router.selectFallbackModel([primary, embeddingModel], excludeId=1)

        # Assert：跨能力不得降级 ⇒ 没有同能力备选 ⇒ None
        assert fallback is None

    def test_fallback_stays_within_same_capability(self) -> None:
        router = ModelRouterService(rng=FakeRng(0.0))
        primary = makeConfig(id=1, name="gpt-4o", capability="chat")
        sameCapability = makeConfig(
            id=2, name="gpt-4o-mini", capability="chat", costInput=0.001,
        )
        embeddingModel = makeConfig(
            id=3, name="text-embedding-3", capability="embedding", costInput=0.0001,
        )

        fallback = router.selectFallbackModel(
            [primary, sameCapability, embeddingModel], excludeId=1
        )

        assert fallback is not None
        assert fallback.id == 2

    def test_vision_model_is_allowed_in_chat_pool(self) -> None:
        # 视觉模型说 chat 协议，是 chat 的超集 ⇒ 不得被误排除
        router = ModelRouterService(rng=FakeRng(0.0))
        vision = makeConfig(id=1, name="qwen-vl", capability="vision")

        selected = router.selectModel([vision], "hi", RoutingContext(sessionId="s1"))

        assert selected.id == 1

    def test_missing_capability_defaults_to_chat(self) -> None:
        # 内存态构造（未落库）时该属性为 None ⇒ 按 DB 默认值 chat 处理
        config = makeConfig(id=1, capability=None)
        assert capabilityOf(config) is ModelCapability.CHAT
        assert isCapabilityCompatible(config, CAPABILITY_CHAT_POOL) is True

    def test_filter_does_not_mutate_input(self) -> None:
        chatModel = makeConfig(id=1, capability="chat")
        embeddingModel = makeConfig(id=2, capability="embedding")
        original = [chatModel, embeddingModel]

        filtered = filterByCapability(original, CAPABILITY_CHAT_POOL)

        assert [c.id for c in filtered] == [1]
        assert [c.id for c in original] == [1, 2]


class TestControlledDataRouting:
    """T03：受控数据不得路由到未授权的外部模型。"""

    def test_internal_provider_is_internal_model(self) -> None:
        config = makeConfig(id=1, provider="ollama")
        assert isInternalModel(config) is True

    def test_loopback_endpoint_is_internal(self) -> None:
        config = makeConfig(id=1, provider="openai_compatible_proxy",
                            endpoint="http://localhost:11434/v1")
        assert isInternalModel(config) is True

    def test_private_network_endpoint_is_internal(self) -> None:
        config = makeConfig(id=1, provider="openai_compatible_proxy",
                            endpoint="http://10.1.2.3:8000/v1")
        assert isInternalModel(config) is True

    def test_public_endpoint_is_external(self) -> None:
        config = makeConfig(id=1, provider="openai_compatible_proxy",
                            endpoint="https://api.deepseek.com/v1")
        assert isInternalModel(config) is False

    def test_internal_model_always_authorized(self) -> None:
        config = makeConfig(id=1, name="local-llm", provider="ollama")
        assert isAuthorizedForControlledData(config, allowlist=frozenset()) is True

    def test_external_model_requires_allowlist(self) -> None:
        config = makeConfig(id=1, name="deepseek-chat",
                            provider="openai_compatible_proxy",
                            endpoint="https://api.deepseek.com/v1")
        assert isAuthorizedForControlledData(config, allowlist=frozenset()) is False
        assert isAuthorizedForControlledData(
            config, allowlist=frozenset({"deepseek-chat"})
        ) is True

    def test_denial_raises_403_with_model_name(self) -> None:
        config = makeConfig(id=1, name="deepseek-chat",
                            provider="openai_compatible_proxy",
                            endpoint="https://api.deepseek.com/v1")
        with pytest.raises(ControlledDataModelDenied) as excInfo:
            assertAuthorizedForControlledData(config, allowlist=frozenset())

        assert excInfo.value.details["code"] == "CONTROLLED_DATA_MODEL_DENIED"
        assert excInfo.value.details["modelName"] == "deepseek-chat"
        assert "deepseek-chat" in excInfo.value.message

    def test_controlled_datasource_flag_is_the_same_source(self) -> None:
        class _Ds:
            table_acl_enabled = True

        assert isControlledDatasource(_Ds()) is True
        assert isControlledDatasource(None) is False

    def test_endpoint_classification(self) -> None:
        assert isInternalEndpoint("http://127.0.0.1:11434/v1") is True
        assert isInternalEndpoint("http://llm-gateway:8080/v1") is True
        assert isInternalEndpoint("https://api.openai.com/v1") is False
        assert isInternalEndpoint(None) is False


class TestEmbeddingIdentityBinding:
    """T06：Embedding 换版不混用向量。"""

    class _Run:
        def __init__(self, model: str | None, dimension: int | None) -> None:
            self.embedding_model = model
            self.embedding_dimension = dimension

    def test_model_mismatch_is_incompatible(self) -> None:
        current = EmbeddingIdentity("ollama", "bge-m3", 1024)
        run = self._Run("text-embedding-3-small", 1536)

        verdict = checkRunEmbeddingCompatibility(run, current)

        assert verdict.isCompatible is False
        assert verdict.reason == "model-mismatch"

    def test_dimension_mismatch_is_incompatible(self) -> None:
        current = EmbeddingIdentity("ollama", "bge-m3", 1024)
        run = self._Run("bge-m3", 768)

        verdict = checkRunEmbeddingCompatibility(run, current)

        assert verdict.isCompatible is False
        assert verdict.reason == "dimension-mismatch"

    def test_same_identity_is_compatible(self) -> None:
        current = EmbeddingIdentity("ollama", "bge-m3", 1024)
        run = self._Run("bge-m3", 1024)

        assert checkRunEmbeddingCompatibility(run, current).isCompatible is True

    def test_legacy_unknown_identity_is_allowed(self) -> None:
        # 存量批次未记录身份 ⇒ 放行（口径见模块说明），不因存量行让检索整体消失
        current = EmbeddingIdentity("ollama", "bge-m3", 1024)
        run = self._Run(None, None)

        verdict = checkRunEmbeddingCompatibility(run, current)

        assert verdict.isCompatible is True
        assert verdict.reason == "legacy-unknown-identity"
