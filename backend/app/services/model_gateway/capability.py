"""能力维度：路由候选池的能力过滤（P1-07.T02）。

## 契约

**同一能力内按既有规则（成本阈值 / 权重 / fallback）选择；跨能力不得降级。**

- Chat 请求失败**不得**落到 Embedding 模型；
- Embedding 请求失败**不得**落到 Chat 模型。

判据落在**数据**上：``llm_config.capability_type``（迁移 0214，默认 ``chat``）。

## 为什么 vision 不排除在 chat 池之外

视觉模型说 chat 协议，是 chat 能力的**超集**（同一套 ``complete`` /
``completeStream`` 入口）。若把 vision 排除出 chat 池，多模态问答会退化成
「无可用模型」。而 embedding / rerank 是**根本不同的 API 形态**
（向量接口 / 排序接口），放进 chat 池必然是错的。

⇒ ``CAPABILITY_CHAT_POOL = {chat, vision}``；embedding / rerank 永远不在其中。

## 兼容性

``capability_type`` 为 ``None``（未落库/内存态构造的配置对象）按 ``chat``
处理——与 DB 默认值一致 ⇒ 存量行为零变化。
"""

from __future__ import annotations

from typing import Any

from app.domain.enums import ModelCapability

#: Chat 候选池允许的能力集合（vision 是 chat 的超集）。
CAPABILITY_CHAT_POOL: frozenset[ModelCapability] = frozenset(
    {ModelCapability.CHAT, ModelCapability.VISION}
)
#: Embedding 候选池（当前实际来源是 ``embedding_provider`` 表，见 baseline.md）。
CAPABILITY_EMBEDDING_POOL: frozenset[ModelCapability] = frozenset(
    {ModelCapability.EMBEDDING}
)
#: Rerank 候选池（当前**无独立调用入口**，见 baseline.md 缺口登记）。
CAPABILITY_RERANK_POOL: frozenset[ModelCapability] = frozenset(
    {ModelCapability.RERANK}
)
#: Vision 候选池（当前**无独立调用入口**；图片走 OCR sidecar）。
CAPABILITY_VISION_POOL: frozenset[ModelCapability] = frozenset(
    {ModelCapability.VISION}
)

#: 能力池 → 人类可读标签（错误文案用）。
_CAPABILITY_LABELS: dict[ModelCapability, str] = {
    ModelCapability.CHAT: "对话",
    ModelCapability.EMBEDDING: "向量",
    ModelCapability.RERANK: "重排",
    ModelCapability.VISION: "视觉",
}


def capabilityLabel(capability: ModelCapability) -> str:
    """能力类型 → 中文标签（错误文案用）。"""
    return _CAPABILITY_LABELS.get(capability, capability.value)


def poolFor(capability: ModelCapability) -> frozenset[ModelCapability]:
    """某能力入口允许的候选能力集合（单一事实源）。"""
    if capability is ModelCapability.CHAT:
        return CAPABILITY_CHAT_POOL
    if capability is ModelCapability.EMBEDDING:
        return CAPABILITY_EMBEDDING_POOL
    if capability is ModelCapability.RERANK:
        return CAPABILITY_RERANK_POOL
    return CAPABILITY_VISION_POOL


def capabilityOf(config: Any) -> ModelCapability:
    """读配置行的能力类型。

    ``None`` / 空串 ⇒ 按 ``chat`` 处理（与 DB 默认值一致；内存态构造的配置对象
    在落库前该属性为 None）。
    """
    raw = getattr(config, "capability_type", None)
    if not raw:
        return ModelCapability.CHAT
    try:
        return ModelCapability(str(raw))
    except ValueError:
        # 取值域由 DB CHECK 约束钉死；这里仍按"非 chat"处理（fail-closed：
        # 无法识别的能力不得被当成对话模型选中）。
        return ModelCapability.VISION


def isCapabilityCompatible(config: Any, allowed: frozenset[ModelCapability]) -> bool:
    """该配置的能力是否在允许集合内。"""
    return capabilityOf(config) in allowed


def filterByCapability(
    configs: list[Any],
    allowed: frozenset[ModelCapability],
) -> list[Any]:
    """按能力过滤候选池。**返回新列表，不改入参**（不可变数据原则）。"""
    return [c for c in configs if isCapabilityCompatible(c, allowed)]
