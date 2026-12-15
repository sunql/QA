"""模型网关（P1-07）：能力契约、敏感数据路由、Embedding 身份绑定。

本包**不另建一套并行网关**——它只提供既有链路缺失的**判据与守卫**：

- ``capability``：能力维度（chat/embedding/rerank/vision）的候选池过滤，
  冻结「跨能力不得降级」契约（T02）。
- ``sensitivity``：受控数据不得路由到未授权的**外部**模型（T03）。
- ``embedding_identity``：Embedding 模型身份与索引批次的绑定判定（T06）。

既有实现（``model_router_service`` / ``model_config_service`` /
``token_usage_service`` / ``llm_retry_policy``）保持原样，本包只在其**边界**
补上缺口。
"""

from app.services.model_gateway.capability import (
    CAPABILITY_CHAT_POOL,
    CAPABILITY_EMBEDDING_POOL,
    CAPABILITY_RERANK_POOL,
    CAPABILITY_VISION_POOL,
    capabilityOf,
    filterByCapability,
    isCapabilityCompatible,
)

__all__ = [
    "CAPABILITY_CHAT_POOL",
    "CAPABILITY_EMBEDDING_POOL",
    "CAPABILITY_RERANK_POOL",
    "CAPABILITY_VISION_POOL",
    "capabilityOf",
    "filterByCapability",
    "isCapabilityCompatible",
]
