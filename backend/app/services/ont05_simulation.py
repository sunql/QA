"""ONT-05 隔离沙箱模拟处理器（**唯一**允许写隔离测试账本的执行体）。

禁止：
- 写任何真实业务表（采购草稿 / 工作流 / 催缴单 / 消息 / 履约任务）；
- 发起任何 ERP/SRM 或网络请求；
- 被非沙箱环境调用（入口处另有两层门禁）。

处理器只计数并返回确定性模拟结果；真正的账本 / 审计落库由执行服务在同一
事务内完成（仅当沙箱门禁通过）。
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class SimulationOutcome:
    """模拟结果（确定性，不含任何真实业务副作用）。"""

    before_qty: Decimal
    target_qty: Decimal
    after_qty: Decimal
    audit_ref: str
    status: str = "SIMULATED"


class SimulationProcessor:
    """可观测的模拟处理器：``calls`` 用于并发/幂等断言。"""

    def __init__(self) -> None:
        self._calls: int = 0

    @property
    def calls(self) -> int:
        return self._calls

    def reset(self) -> None:
        self._calls = 0

    async def register(
        self,
        *,
        beforeQty: Decimal,
        targetQty: Decimal,
        simulationId: str,
    ) -> SimulationOutcome:
        """记录一次模拟登记（递增调用计数后立即返回）。"""
        self._calls += 1
        return SimulationOutcome(
            before_qty=beforeQty,
            target_qty=targetQty,
            after_qty=beforeQty,
            audit_ref=f"SIM-AUDIT-{simulationId[:16]}",
        )


simulationProcessor = SimulationProcessor()
