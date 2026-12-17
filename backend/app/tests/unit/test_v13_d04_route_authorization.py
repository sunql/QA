"""D04 · P1-07 路由层「许可交集」（V1.3）。

TDD RED。任务书 D04.02：「**在原路由强制许可交集**，指定模型、旧亲和及降级都
重新判定。受控数据空名单拒绝外部调用，模拟供应商计数必须为 0。」

前置事实（D04.01 取证结论）：受控数据授权闸此前**只在**
``chat_service._buildPipelineContext`` 一处生效，**路由器本身**不做交集 ——
凡是不走 chat 入口、直接调 ``ModelRouterService.selectModel`` 的链路
（L4 / report / doc_qa / wiki_qa / 研究）都拿不到这道闸。

⇒ 本套用例把契约钉在**路由器**上：

- 受控数据 + 空授权名单 ⇒ 外部模型**一个都不许进候选池**（拒绝，不是降级）；
- 旧亲和模型若已被撤授权 ⇒ **不得**沿用（亲和在交集之后判定）；
- 降级候选同样过交集（不得降级到未授权外部模型）；
- 软预算降级**只在合规集合内**挑最便宜（不得挑到被禁外发的便宜模型）；
- 跨能力不降级（rerank / vision 未配置 ⇒ 明确不可用，绝不偷偷调外部模型）。
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.domain.enums import ModelCapability
from app.domain.exceptions import (
    ControlledDataModelDenied,
    NoModelForCapabilityError,
)
from app.services.model_gateway.authorization import AuthorizationContext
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
    endpoint: str | None = "https://api.openai.com/v1",
    capability: str = "chat",
    costInput: float = 0.03,
    threshold: float = 1.0,
    weight: int = 10,
    active: bool = True,
):
    """构造一条内存态 ``LlmConfig``（不落库）。"""
    from app.domain.models import LlmConfig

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
        cost_threshold=Decimal(str(threshold)),
        is_active=active,
        capability_type=capability,
    )


def internalConfig(*, id: int, name: str = "local-llm", **kwargs):
    """内部模型（本地部署）—— 受控数据下恒授权。"""
    return makeConfig(
        id=id,
        name=name,
        provider="ollama",
        endpoint="http://localhost:11434/v1",
        **kwargs,
    )


def controlled(*, allowlist: tuple[str, ...] = ()) -> AuthorizationContext:
    """受控数据 + 指定授权名单（默认空名单 = 无外部模型被授权）。"""
    return AuthorizationContext(
        controlled=True,
        allowlist=frozenset(allowlist),
        datasourceId=7,
    )


# ---------------------------------------------------------------------------
# 许可交集：候选池
# ---------------------------------------------------------------------------


class TestAuthorizationIntersection:
    def test_uncontrolled_pool_is_not_filtered(self) -> None:
        """默认（不受控）⇒ 不过滤（存量行为零变化）。"""
        router = ModelRouterService(rng=FakeRng(0.0))
        external = makeConfig(id=1, name="ext-model")

        selected = router.selectModel(
            [external], "hi", RoutingContext(sessionId="s1")
        )

        assert selected.id == 1

    def test_controlled_with_empty_allowlist_rejects_external_only_pool(self) -> None:
        """受控数据 + 空名单 + 只有外部模型 ⇒ 拒绝（不是降级、不是 500）。"""
        router = ModelRouterService(rng=FakeRng(0.0))
        external = makeConfig(id=1, name="ext-model")

        with pytest.raises(ControlledDataModelDenied):
            router.selectModel(
                [external],
                "hi",
                RoutingContext(sessionId="s1"),
                authorization=controlled(),
            )

    def test_controlled_keeps_allowlisted_external_model(self) -> None:
        """授权名单内的外部模型 ⇒ 正常可选。"""
        router = ModelRouterService(rng=FakeRng(0.0))
        external = makeConfig(id=1, name="ext-model")

        selected = router.selectModel(
            [external],
            "hi",
            RoutingContext(sessionId="s1"),
            authorization=controlled(allowlist=("ext-model",)),
        )

        assert selected.id == 1

    def test_internal_model_needs_no_allowlist(self) -> None:
        """内部模型（数据不出内网）⇒ 受控数据下恒可用。"""
        router = ModelRouterService(rng=FakeRng(0.0))
        internal = internalConfig(id=1)

        selected = router.selectModel(
            [internal],
            "hi",
            RoutingContext(sessionId="s1"),
            authorization=controlled(),
        )

        assert selected.id == 1

    def test_authorization_does_not_mutate_input_pool(self) -> None:
        """交集返回**新列表**，不改入参（不可变数据原则）。"""
        router = ModelRouterService(rng=FakeRng(0.0))
        external = makeConfig(id=1, name="ext-model")
        pool = [external]

        with pytest.raises(ControlledDataModelDenied):
            router.selectModel(
                pool,
                "hi",
                RoutingContext(sessionId="s1"),
                authorization=controlled(),
            )

        assert pool == [external]
        assert external.id == 1


# ---------------------------------------------------------------------------
# 环境上下文（ContextVar）：路由签名零变化，闸门仍然生效
# ---------------------------------------------------------------------------


class TestAmbientAuthorizationContext:
    """许可交集经**当前执行上下文**传递（路由器的公开签名不变）。

    为什么重要：路由器的 ``selectModel(configs, prompt, ctx)`` 被大量测试
    替身实现（``def selectModel(self, configs, prompt, ctx)``）⇒ 给它加参数
    会让所有替身失效（替身形状 ≠ 生产形状）。ContextVar 承载 ⇒ 签名零变化。
    """

    def test_ambient_context_is_enforced_without_explicit_argument(self) -> None:
        from app.services.model_gateway.authorization import (
            clearAuthorization,
            recordAuthorization,
        )

        router = ModelRouterService(rng=FakeRng(0.0))
        external = makeConfig(id=1, name="ext-model")
        try:
            recordAuthorization(controlled())
            with pytest.raises(ControlledDataModelDenied):
                router.selectModel([external], "hi", RoutingContext(sessionId="s1"))
        finally:
            clearAuthorization()

    def test_ambient_context_is_inherited_by_fallback_selection(self) -> None:
        """降级路径同样读到环境上下文（同一份合规集合）。"""
        from app.services.model_gateway.authorization import (
            clearAuthorization,
            recordAuthorization,
        )

        router = ModelRouterService(rng=FakeRng(0.0))
        primary = makeConfig(id=1, name="primary-ext")
        forbidden = makeConfig(id=2, name="forbidden-ext", costInput=0.001)
        try:
            recordAuthorization(controlled())
            fallback = router.selectFallbackModel([primary, forbidden], excludeId=1)
        finally:
            clearAuthorization()

        assert fallback is None

    def test_cleared_context_disables_enforcement(self) -> None:
        from app.services.model_gateway.authorization import (
            clearAuthorization,
            recordAuthorization,
        )

        router = ModelRouterService(rng=FakeRng(0.0))
        external = makeConfig(id=1, name="ext-model")
        try:
            recordAuthorization(controlled())
            clearAuthorization()
            selected = router.selectModel(
                [external], "hi", RoutingContext(sessionId="s1")
            )
        finally:
            clearAuthorization()

        assert selected.id == 1


# ---------------------------------------------------------------------------
# X01：旧亲和模型已被撤授权 ⇒ 不得沿用
# ---------------------------------------------------------------------------


class TestAffinityIsRejudged:
    def test_affinity_to_unauthorized_model_is_not_reused(self) -> None:
        """X01：上一轮用的模型已被撤授权 ⇒ 本轮不得沿用它。"""
        router = ModelRouterService(rng=FakeRng(0.0), affinityTurns=3)
        revoked = makeConfig(id=1, name="revoked-ext")
        allowed = makeConfig(id=2, name="allowed-ext")
        ctx = RoutingContext(sessionId="s1", sessionTurnCount=1, priorModelId=1)

        selected = router.selectModel(
            [revoked, allowed],
            "hi",
            ctx,
            authorization=controlled(allowlist=("allowed-ext",)),
        )

        assert selected.id == 2

    def test_affinity_to_unauthorized_model_is_rejected_when_only_candidate(self) -> None:
        """X01 极端形态：唯一候选是已撤授权的旧亲和模型 ⇒ 拒绝而非沿用。"""
        router = ModelRouterService(rng=FakeRng(0.0), affinityTurns=3)
        revoked = makeConfig(id=1, name="revoked-ext")
        ctx = RoutingContext(sessionId="s1", sessionTurnCount=1, priorModelId=1)

        with pytest.raises(ControlledDataModelDenied):
            router.selectModel(
                [revoked], "hi", ctx, authorization=controlled()
            )


# ---------------------------------------------------------------------------
# X02：软预算降级只在合规集合内
# ---------------------------------------------------------------------------


class TestBudgetDegradationStaysAuthorized:
    def test_over_budget_degrades_to_cheapest_authorized_model(self) -> None:
        """X02：超预算 + 最便宜的模型被禁外发 ⇒ 降级只能落在**合规集合**内。"""
        router = ModelRouterService(rng=FakeRng(0.0))
        cheapButForbidden = makeConfig(id=1, name="cheap-ext", costInput=0.001)
        pricierAllowed = makeConfig(id=2, name="allowed-ext", costInput=0.5)
        ctx = RoutingContext(sessionId="s1", sessionCost=999.0, sessionTurnCount=0)

        selected = router.selectModel(
            [cheapButForbidden, pricierAllowed],
            "hi",
            ctx,
            authorization=controlled(allowlist=("allowed-ext",)),
        )

        assert selected.id == 2

    def test_over_budget_with_only_forbidden_cheapest_is_rejected(self) -> None:
        """X02 极端形态：合规集合为空 ⇒ 拒绝（不得为了降级而放宽授权）。"""
        router = ModelRouterService(rng=FakeRng(0.0))
        cheapButForbidden = makeConfig(id=1, name="cheap-ext", costInput=0.001)
        ctx = RoutingContext(sessionId="s1", sessionCost=999.0, sessionTurnCount=0)

        with pytest.raises(ControlledDataModelDenied):
            router.selectModel(
                [cheapButForbidden], "hi", ctx, authorization=controlled()
            )


# ---------------------------------------------------------------------------
# 降级候选同样过交集
# ---------------------------------------------------------------------------


class TestFallbackIsRejudged:
    def test_fallback_excludes_unauthorized_models(self) -> None:
        """降级候选池同样过交集：不得降级到未授权外部模型。"""
        router = ModelRouterService(rng=FakeRng(0.0))
        primary = makeConfig(id=1, name="primary-ext")
        forbidden = makeConfig(id=2, name="forbidden-ext", costInput=0.001)
        allowed = makeConfig(id=3, name="allowed-ext", costInput=0.5)

        fallback = router.selectFallbackModel(
            [primary, forbidden, allowed],
            excludeId=1,
            authorization=controlled(allowlist=("allowed-ext",)),
        )

        assert fallback is not None
        assert fallback.id == 3

    def test_fallback_returns_none_when_only_unauthorized_remain(self) -> None:
        """没有合规降级候选 ⇒ 返回 None（由调用方给出明确失败，不是静默降级）。"""
        router = ModelRouterService(rng=FakeRng(0.0))
        primary = makeConfig(id=1, name="primary-ext")
        forbidden = makeConfig(id=2, name="forbidden-ext", costInput=0.001)

        fallback = router.selectFallbackModel(
            [primary, forbidden],
            excludeId=1,
            authorization=controlled(),
        )

        assert fallback is None


# ---------------------------------------------------------------------------
# X07：重排 / 视觉未配置 ⇒ 明确不可用，绝不偷偷调用外部模型
# ---------------------------------------------------------------------------


class TestCapabilityUnavailable:
    def test_rerank_without_candidates_raises_capability_error(self) -> None:
        """X07：只有 chat 模型时请求 rerank ⇒ 明确「无该能力模型」（503）。"""
        router = ModelRouterService(rng=FakeRng(0.0))
        chatOnly = makeConfig(id=1, name="gpt-4o", capability="chat")

        with pytest.raises(NoModelForCapabilityError):
            router.selectModel(
                [chatOnly],
                "hi",
                RoutingContext(sessionId="s1"),
                capability=ModelCapability.RERANK,
            )

    def test_vision_without_candidates_raises_capability_error(self) -> None:
        """X07：视觉未配置 ⇒ 明确不可用（不落到 chat 模型顶替）。"""
        router = ModelRouterService(rng=FakeRng(0.0))
        chatOnly = makeConfig(id=1, name="gpt-4o", capability="chat")

        with pytest.raises(NoModelForCapabilityError):
            router.selectModel(
                [chatOnly],
                "hi",
                RoutingContext(sessionId="s1"),
                capability=ModelCapability.VISION,
            )

    def test_capability_check_precedes_authorization_check(self) -> None:
        """能力不可用优先报「无该能力模型」，不得被授权闸文案盖住。"""
        router = ModelRouterService(rng=FakeRng(0.0))
        chatOnly = makeConfig(id=1, name="gpt-4o", capability="chat")

        with pytest.raises(NoModelForCapabilityError):
            router.selectModel(
                [chatOnly],
                "hi",
                RoutingContext(sessionId="s1"),
                capability=ModelCapability.EMBEDDING,
                authorization=controlled(),
            )


# ---------------------------------------------------------------------------
# 早于 _buildPipelineContext 的分支（AGENT_RUN / 供应商 360 / 供应商风险）
# ---------------------------------------------------------------------------


class TestEarlyBranchesAreGated:
    """这些分支在 ``_buildPipelineContext`` **之前**就解析 LLM 客户端。

    ⇒ 若不在解析前登记许可交集，它们会在「授权上下文尚未登记」时先解析出
    一个外部模型客户端，把受控数据发给未授权的外部模型。

    断言口径：**源码顺序**（与仓内既有的 ``TestFactoryWiring`` 同款：这类
    「顺序不变量」用源码定位最直接、也最不容易被替身绕过）。
    """

    def test_l4_branch_registers_authorization_first(self) -> None:
        import inspect

        from app.services.chat_l4 import L4Mixin

        src = inspect.getsource(L4Mixin._runL4AgentLoop)
        assert "_registerAuthorizationForDatasource" in src
        assert src.index("_registerAuthorizationForDatasource") < src.index(
            "_resolveChatLlmClient"
        )

    def test_domain_branches_register_authorization_first(self) -> None:
        """供应商风险 / Agent 直调两条分支：登记早于解析 LLM 客户端。

        ⚠️ ``_handleSupplier360`` / ``_handleGraphReasoning`` **不调 LLM**
        （确定性聚合路径）⇒ 不需要登记，断言只覆盖真正解析 LLM 客户端的分支。
        """
        import inspect

        from app.services.chat_domain import DomainCommandMixin

        for name in ("_handleSupplierRisk", "_handleAgentRun"):
            body = inspect.getsource(getattr(DomainCommandMixin, name))
            assert "_registerAuthorizationForDatasource" in body, name
            assert body.index("_registerAuthorizationForDatasource") < body.index(
                "_resolveChatLlmClient"
            ), name

    def test_non_llm_branches_do_not_need_registration(self) -> None:
        """不调 LLM 的分支（360° 视图 / 图谱推理）⇒ 不引入多余的登记。"""
        import inspect

        from app.services.chat_domain import DomainCommandMixin

        for name in ("_handleSupplier360", "_handleGraphReasoning"):
            body = inspect.getsource(getattr(DomainCommandMixin, name))
            assert "_resolveChatLlmClient" not in body, name


class TestRegisterAuthorizationForDatasource:
    """``_registerAuthorizationForDatasource`` 的判定口径（替身 + 内存态配置）。"""

    def _service(self, ds):
        from types import SimpleNamespace

        class _Ds:
            async def get(self, _session, _id):
                return ds

        return SimpleNamespace(_datasource=_Ds())

    def _ds(self, *, controlled: bool):
        from types import SimpleNamespace

        return SimpleNamespace(id=7, table_acl_enabled=controlled)

    async def test_controlled_datasource_registers_enforcing_context(self) -> None:
        from app.services.chat_service import ChatService

        stub = self._service(self._ds(controlled=True))
        authz = await ChatService._registerAuthorizationForDatasource(stub, None, 7)

        assert authz.controlled is True
        assert authz.datasourceId == 7

    async def test_uncontrolled_datasource_registers_permissive_context(self) -> None:
        from app.services.chat_service import ChatService

        stub = self._service(self._ds(controlled=False))
        authz = await ChatService._registerAuthorizationForDatasource(stub, None, 7)

        assert authz.controlled is False

    async def test_unreadable_datasource_does_not_raise(self) -> None:
        """读不到数据源 ⇒ 按不受控处理且**不抛**（这些分支的契约是「失败就降级」）。"""
        from types import SimpleNamespace

        from app.services.chat_service import ChatService

        class _Ds:
            async def get(self, _session, _id):
                raise RuntimeError("datasource not found")

        stub = SimpleNamespace(_datasource=_Ds())
        authz = await ChatService._registerAuthorizationForDatasource(stub, None, 7)

        assert authz.controlled is False
