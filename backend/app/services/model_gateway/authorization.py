"""许可交集（受控数据 → 模型授权）在**路由层**的收口（P1-07 · D04）。

## 为什么在路由层收口

D04.01 取证结论：受控数据授权闸此前**只**接在 ``chat_service`` 的入口上，
**路由器本身不做交集**。凡是不走 chat 入口、直接调
``ModelRouterService.selectModel`` 的链路（L4 / report / doc_qa / wiki_qa /
研究）都拿不到这道闸 —— 「受控数据不得发给未授权外部模型」只在**一条**链路上
成立。

⇒ 把交集下沉到**路由器**：候选池在进入加权 / 阈值 / 亲和判定**之前**先过
授权交集，于是「选主模型」「沿用旧亲和模型」「降级到备选」三条路径**共用**
同一份合规集合 ⇒ 不存在「某条路径绕过授权」的口子。

## 口径不变

判据仍与数据表权限**同源**（``data_source.table_acl_enabled``，见
:mod:`app.services.model_gateway.sensitivity`），授权名单仍是
``system_config.LLM_CONTROLLED_DATA_ALLOWED_MODELS``。本模块**不引入第二套
敏感判定**，只把既有判定搬到一个能被所有路由调用方复用的位置。

## 默认行为

``AuthorizationContext()`` ⇒ ``controlled=False`` ⇒ 交集为空（不过滤）⇒
**存量链路零行为变化**。受控与否由调用方按数据源判定后显式传入。
"""

from __future__ import annotations

import logging
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from app.services.model_gateway.sensitivity import (
    filterAuthorizedForControlledData,
    isAuthorizedForControlledData,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AuthorizationContext:
    """一次请求的「许可交集」上下文（**不可变**）。

    Attributes:
        controlled: 本次请求是否处理**受控数据**。``False`` ⇒ 不做授权交集。
        allowlist: 受控数据可用的**外部**模型授权名单（``model_name`` 集合）。
        datasourceId: 仅用于错误详情（不参与判定）。
    """

    controlled: bool = False
    allowlist: frozenset[str] = frozenset()
    datasourceId: int | None = None

    @property
    def isEnforced(self) -> bool:
        """是否启用授权交集（不受控 ⇒ 不启用）。"""
        return self.controlled

    def intersects(self, configs: list[Any]) -> list[Any]:
        """返回被授权处理受控数据的候选。**返回新列表，不改入参**。"""
        if not self.controlled:
            return list(configs)
        return filterAuthorizedForControlledData(
            list(configs), allowlist=self.allowlist
        )

    def permits(self, config: Any) -> bool:
        """该配置是否被授权处理受控数据（不受控 ⇒ 恒 True）。"""
        if not self.controlled:
            return True
        return isAuthorizedForControlledData(config, allowlist=self.allowlist)


#: **当前执行上下文**里的许可交集（ContextVar）。
#:
#: 为什么用「环境上下文」而不是给 ``ModelRouterService`` 的方法加参数：
#: 路由器的公开签名（``selectModel(configs, prompt, ctx)`` /
#: ``selectFallbackModel(configs, excludeId)``）被**大量测试替身**实现
#: （``def selectModel(self, configs, prompt, ctx)``）。加参数会让所有替身
#: 立刻失效（替身形状 ≠ 生产形状）⇒ 用 ContextVar 承载，**签名零变化**，
#: 替身与生产代码都无需改。
#:
#: 可见性：ContextVar 只在**当前任务**内可见 ⇒ 每个 HTTP 请求一个新任务 ⇒
#: 不会跨请求串味（与 ``execution_recorder`` 同款做法）。
_authorization: ContextVar[AuthorizationContext | None] = ContextVar(
    "qa_model_authorization", default=None
)


def recordAuthorization(context: AuthorizationContext) -> None:
    """登记当前执行上下文的许可交集（覆盖式）。"""
    _authorization.set(context)


def peekAuthorization() -> AuthorizationContext | None:
    """读取当前执行上下文的许可交集（无 ⇒ None = 不做交集）。"""
    return _authorization.get()


def clearAuthorization() -> None:
    """清空当前执行上下文的许可交集（测试 / 请求边界复位用）。"""
    _authorization.set(None)


__all__ = [
    "AuthorizationContext",
    "clearAuthorization",
    "peekAuthorization",
    "recordAuthorization",
]
