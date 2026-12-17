"""场景适配器（V1.3 · A02 · P1-01）。

把**领域特有规则**从通用 Chat 编排里挪出去：编排层只认「问题预处理」这一钩子，
采购域的名字→编码预解析留在采购场景适配器里。

当前落点：原 ``ChatService._prepareSupplierQuestion`` 的 supplier name → code
预解析（immutable replace，零 DB 开销路径保持原样：无关键词/纯数字编码直接返回
原 dto）。行为与搬迁前逐字一致。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.schemas import ChatRequest


class ProcurementScenarioAdapter:
    """采购场景规则适配器（当前只有问题预处理；后续扩展点在此收敛）。"""

    def __init__(self, resolver: Any) -> None:
        self._resolver = resolver

    async def prepareQuestion(
        self, session: AsyncSession, dto: ChatRequest
    ) -> ChatRequest:
        """supplier name → code 预解析（immutable replace；失败抛 ValidationError）。"""
        resolved = await self._resolver.resolve(dto.question, session)
        if resolved is None or resolved.original_name is None:
            return dto
        return dto.model_copy(
            update={"question": self._resolver.apply(dto.question, resolved)}
        )


__all__ = ["ProcurementScenarioAdapter"]
